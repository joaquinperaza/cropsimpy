"""ADK drives the hosted agent. All actual tools run in the user's IDE."""
import asyncio
import json
import logging
from typing import Any

from google.adk import Runner
from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.events import Event
from google.adk.models import BaseLlm, LlmResponse
from google.adk.sessions import InMemorySessionService
from google.adk.tools import BaseTool
from google.genai import types

from gemini import Gemini, _input_parts
from gpu import GPUError

# No provider traces, workspace arguments or raw model errors in container logs.
for namespace in ("google.adk", "google_adk"):
    logging.getLogger(namespace).setLevel(logging.CRITICAL)
APP = "cropy"
USER = "anonymous"


class WorkspaceTool(BaseTool):
    """The Runner defers each call until the IDE returns its signed continuation."""

    def __init__(self, spec, pending):
        super().__init__(name=spec["name"], description=spec["description"], is_long_running=True)
        self.schema = spec["parameters"]
        self.pending = pending

    def _get_declaration(self):
        return types.FunctionDeclaration(name=self.name, description=self.description,
                                         parameters_json_schema=self.schema)

    async def run_async(self, *, args, tool_context):
        self.pending[tool_context.function_call_id] = (self.name, args)
        # No execution, filesystem, subprocess or approval on Debian. Returning
        # None on a long-running ADK tool suspends its call without a fake result.
        return None


def transcript(messages):
    """Hydrate a bounded ADK session from *validated* whole Turn groups.

    Starting from the last accepted result makes retries transactional. No
    parallel session DB, orphaned function responses or repeated side effects.
    """
    pending = {}
    for m in messages:
        if m.get("tool_calls"):
            parts = []
            for call in m["tool_calls"]:
                fn = call["function"]
                # Never expose Gemini's provider ID to the IDE or vice versa.
                ident = "adk-" + call["id"]
                pending[call["id"]] = (ident, fn["name"])
                parts.append(types.Part(function_call=types.FunctionCall(
                    id=ident, name=fn["name"], args=json.loads(fn["arguments"]))))
            yield types.Content(role="model", parts=parts)
            results = []
        elif m["role"] == "tool":
            ident, name = pending.pop(m["tool_call_id"])
            results.append(types.Part(function_response=types.FunctionResponse(
                id=ident, name=name, response=json.loads(m["content"]))))
            if not pending:
                yield types.Content(role="user", parts=results)
        else:
            yield types.Content(role="model" if m["role"] == "assistant" else "user",
                                parts=[types.Part.model_validate(p) for p in _input_parts(m["content"])])
    if pending:
        raise GPUError("Cropy is waiting for a tool result.")


def wire_contents(contents, messages):
    """Restore exact signed model parts and Gemini IDs after ADK pairs the results."""
    signed = iter(m["gemini_parts"] for m in messages if m.get("tool_calls"))
    calls = []
    output = []
    for content in contents:
        data = content.model_dump(by_alias=True, mode="json", exclude_none=True)
        parts = data["parts"]
        if any("functionCall" in p for p in parts):
            original = next(signed)
            calls = [p["functionCall"] for p in original if "functionCall" in p]
            if [p["functionCall"]["name"] for p in parts if "functionCall" in p] != [c["name"] for c in calls]:
                raise GPUError("Cropy could not match this tool batch.")
            data["parts"] = original
        elif any("functionResponse" in p for p in parts):
            responses = [p["functionResponse"] for p in parts if "functionResponse" in p]
            for response, call in zip(responses, calls, strict=True):
                if response["name"] != call["name"]:
                    raise GPUError("Cropy could not match a tool result.")
                response.pop("id", None)
                if "id" in call:
                    response["id"] = call["id"]
            calls = []
        else:
            for part in parts:
                if "inlineData" in part:
                    # GenAI serializes bytes as URL-safe base64, REST takes standard base64.
                    blob = part["inlineData"]
                    blob["data"] = blob["data"].replace("-", "+").replace("_", "/")
        output.append(data)
    if calls or next(signed, None) is not None:
        raise GPUError("Cropy could not restore the tool history.")
    return output


class PrivateModel(BaseLlm):
    """Use ADK's prompt, declarations and events over the isolated TLS transport."""

    transport: Any
    body: dict
    result: dict | None = None

    async def generate_content_async(self, llm_request, stream=False):
        config = llm_request.config
        tools = []
        for group in config.tools or []:
            for fn in group.function_declarations or []:
                tools.append({"function": {"name": fn.name, "description": fn.description,
                                           "parameters": fn.parameters_json_schema}})
        params = dict(self.body, tools=tools,
                      messages=[{"role": "system", "content": config.system_instruction}],
                      adk_contents=wire_contents(llm_request.contents, self.body["messages"]))
        # The public gateway runs this private event loop on a worker thread.
        # Its existing cancellation watcher can interrupt the HTTP socket.
        self.result = self.transport(params)
        choice = self.result["choices"][0]
        message = choice["message"]
        calls = message.get("tool_calls") or []
        if (choice.get("finish_reason") == "length" or len(calls) > 5 or
                any(c["function"]["name"] not in llm_request.tools_dict for c in calls)):
            # Return the rejected proposal to Turn for its bounded regeneration
            # or error handling. No part of this batch may reach a tool.
            raise InvalidProposal
        if calls:
            parts = [types.Part(function_call=types.FunctionCall(
                name=c["function"]["name"], args=c["function"]["arguments"])) for c in calls]
        else:
            parts = [types.Part(text=message["content"])]
        yield LlmResponse(content=types.Content(role="model", parts=parts))


class InvalidProposal(Exception):
    pass


async def run_step(transport, model, body):
    # The browser may take minutes to approve a run. A Runner lives for one
    # dispatch only. The existing private Turn owns expiry, replay and quotas.
    pending = {}
    tools = [WorkspaceTool(t["function"], pending) for t in body.get("tools", ())]
    body = dict(body)
    repairs = body.pop("_repairs", None)  # Never pass private memory handles to the transport.
    llm = PrivateModel(model=model, transport=transport, body=body)
    agent = LlmAgent(name="Cropy", model=llm, static_instruction=body["messages"][0]["content"],
                     tools=tools, before_model_callback=repairs.before_model if repairs else None)
    service = InMemorySessionService()
    session = await service.create_session(app_name=APP, user_id=USER)
    history = list(transcript(body["messages"][1:]))
    for content in history[:-1]:
        event = Event(author="Cropy" if content.role == "model" else "user",
                      invocation_id=session.id, content=content)
        if calls := event.get_function_calls():
            event.long_running_tool_ids = {c.id for c in calls}
        await service.append_event(session=session, event=event)
    runner = Runner(app_name=APP, agent=agent, session_service=service,
                    memory_service=repairs.service if repairs else None)
    requested = []
    try:
        async for event in runner.run_async(user_id=USER, session_id=session.id, new_message=history[-1],
                                            run_config=RunConfig(max_llm_calls=1)):
            requested.extend(event.get_function_calls())
    except InvalidProposal:
        return llm.result
    finally:
        await runner.close()
    if llm.result is None or len(requested) != len(pending):
        raise GPUError("Cropy could not dispatch all actions.")
    message = llm.result["choices"][0]["message"]
    if requested:
        # Dispatch only what ADK actually resolved to a registered, deferred tool.
        message["tool_calls"] = [{"function": {"name": pending[c.id][0], "arguments": pending[c.id][1]}}
                                 for c in requested]
    return llm.result


class AdkGemini(Gemini):
    def status(self):
        return dict(super().status(), runtime="google-adk")

    def chat(self, body, *, cancelled=None):
        if body["max_tokens"] <= 6:  # Existing independent topic gate.
            return super().chat(body, cancelled=cancelled)
        send = super().chat
        try:
            return asyncio.run(run_step(lambda p: send(p, cancelled=cancelled), self.model, body))
        except GPUError:
            raise
        except Exception as exc:
            print("ADK dispatch failed", type(exc).__name__, flush=True)
            raise GPUError("Cropy could not process this step. Try again.") from None


class HostedAgent:
    """Keep the same model and signature chain until a workspace task ends."""

    provider = "gemini"

    def __init__(self, keys, model, advanced):
        self.primary = AdkGemini(keys, model=model)
        self.advanced = self.primary if model == advanced else AdkGemini(keys, model=advanced)

    def chat(self, body):
        # 'advanced' is private server state, never an IDE request parameter.
        client = self.advanced if body.get("advanced") else self.primary
        return client.chat(body)

    def status(self):
        return dict(self.primary.status(), advanced=self.advanced.model)

    def close(self):
        self.primary.close()
        if self.primary is not self.advanced:
            self.advanced.close()

    def cancel(self):
        self.primary.cancel()
        if self.primary is not self.advanced:
            self.advanced.cancel()
