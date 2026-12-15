"""Griffe extension that documents the fields of a class from the comments beside them.

cropsimpy's data classes describe each field in a comment at the end of its line::

    srad: float | None = None  # solar radiation, MJ m-2 d-1

mkdocstrings only shows attributes that have a docstring, so those fields would be missing from
the API reference. This extension collects the fields of every class into an "Attributes" table
of the class documentation, with the comment as the description.
"""

import io
import textwrap
import tokenize

import griffe


def _comment(lines: list[str]) -> str:
    """Return the last comment in some lines of source code, without its ``#``."""
    source = textwrap.dedent("\n".join(line.rstrip("\n") for line in lines)) + "\n"
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return ""
    comments = [token.string for token in tokens if token.type == tokenize.COMMENT]
    return comments[-1].lstrip("#").strip() if comments else ""


class FieldComments(griffe.Extension):
    """Add an "Attributes" section to classes whose fields carry comments."""

    def on_class_members(self, *, cls: griffe.Class, agent, **kwargs) -> None:
        fields = []
        for name, member in cls.members.items():
            if not member.is_attribute or name.startswith("_") or member.docstring:
                continue
            try:
                description = _comment(member.lines)
            except (OSError, ValueError):
                description = ""
            fields.append(
                griffe.DocstringAttribute(
                    name=name, annotation=member.annotation, description=description
                )
            )
        if not any(field.description for field in fields):
            return
        if cls.docstring is None:
            cls.docstring = griffe.Docstring(
                "",
                parent=cls,
                parser=agent.docstring_parser,
                parser_options=agent.docstring_options,
            )
        cls.docstring.parsed.append(griffe.DocstringSectionAttributes(fields))
