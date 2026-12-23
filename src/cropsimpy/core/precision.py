"""Arithmetic at the interface between crops and the shared soil processes.

FORTRAN REAL stores 24 significant binary digits. A positive remainder after
seed and shell growth can move the root front, even when that remainder is too
small to appear in an output file. Run the shared routines with the crop's
arithmetic for the duration of each LAND phase. The context is local to the
current task, including nested and interleaved simulations.
"""

import math
from contextvars import ContextVar
from functools import partial, wraps

from cropsimpy.crops.codes import crop_is_ported

from .acceleration import native as _accelerator
from .fortran import single

_use_real = ContextVar("cropsimpy_real", default=False)
crop_real = _use_real.get


def land_precision(method):
    """Select arithmetic for construction and subsequent phases, even on errors."""

    @wraps(method)
    def scoped(land, *args, **kwargs):
        if method.__name__ == "__init__":
            from .simulation import treatment_entry

            experiment = args[0] if args else kwargs["experiment"]
            treatment = args[1] if len(args) > 1 else kwargs["treatment"]
            treatment_data = treatment_entry(experiment, treatment, kwargs.get("rotation", 0))
            entry = experiment.cultivar(treatment_data.cu)
            code = (entry.cr or "").upper() if entry else ""
        else:
            code = land.crop_code
        # Every crop of a ported model, and a fallow: the registry decides, so that the soil
        # of a newly ported crop cannot run in double precision by omission.
        enabled = code == "FA" or crop_is_ported(code)
        if enabled == crop_real():
            return method(land, *args, **kwargs)
        token = _use_real.set(enabled)
        try:
            return method(land, *args, **kwargs)
        finally:
            _use_real.reset(token)

    return scoped


def rounded(value):
    """Round a REAL while retaining exact integers, flags and record fields."""
    return single(value) if isinstance(value, float) and crop_real() else value


def power(base, exponent):
    if not crop_real():
        return base**exponent
    if isinstance(exponent, int) or exponent == 2.0:
        return rounded(rounded(base) ** exponent)
    if exponent == 0:
        return 1.0
    if _accelerator is not None:
        result = _accelerator.pow_real(base, exponent)
        if result is not None:
            return result
    from cropsimpy.crops.crgro._power import pow_real

    return pow_real(base, exponent)


def powf(base, exponent):
    """Return ``base**exponent`` when the exponent is a variable of the Fortran program.

    `power` takes an exponent of two as the product that gfortran writes for a constant. With
    a variable the program calls ``powf`` whatever its value, a coefficient of a genotype file
    that is 2.0 too, and ``powf`` does not always give the rounded product.
    """
    if not crop_real():
        return base**exponent
    if exponent == 0:
        return 1.0
    if _accelerator is not None:
        result = _accelerator.pow_real(base, exponent)
        if result is not None:
            return result
    from cropsimpy.crops.crgro._power import pow_real

    return pow_real(base, exponent)


def total(values, start=0):
    """Fortran adds items in sequence with an assignment after each addition."""
    if not crop_real():
        return sum(values, start)
    for value in values:
        start = rounded(start + rounded(value))
    return start


def exp(x):
    if not crop_real():
        return math.exp(x)
    if _accelerator is not None:
        return _accelerator.exp_real(x)
    from cropsimpy.crops.crgro._power import exp_real

    return exp_real(x)


def atan(x):
    if not crop_real():
        return math.atan(x)
    from cropsimpy.spam._optics import atanf

    return atanf(x)


def log(x):
    if not crop_real():
        return math.log(x)
    from cropsimpy.spam._optics import logf

    return logf(x)


def sin(x):
    if not crop_real():
        return math.sin(x)
    from cropsimpy.weather._real import sinf

    return sinf(x)


def add(first: float, *remaining: float) -> float:
    """Add operands from left to right as in a Fortran expression."""
    value = rounded(first)
    for term in remaining:
        value = rounded(value + rounded(term))
    return value


# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunPro, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this
# software is freely granted, provided that this notice
# is preserved.
# Reduction constants from glibc 2.36, sysdeps/ieee754/flt-32/e_log10f.c
def log10(value: float) -> float:
    """Base-ten logarithm of OXLAYER's positive urea concentration."""
    if not crop_real():
        return math.log10(value)
    from cropsimpy.spam._optics import logf

    f = single
    fraction, exponent = math.frexp(f(value))
    if exponent > 0:
        fraction *= 2.0
        exponent -= 1
    correction = f(f(exponent * f(7.9034151668e-7)) + f(f(4.3429449201e-1) * logf(fraction)))
    return f(correction + f(exponent * f(3.0102920532e-1)))


def _native_kernel(method, *, real=False):
    """Specialize soil arithmetic once per kernel and precision.

    Read the package's own function, never a simulation input. Extract its code
    object without evaluating decorators, annotations or default expressions.
    Source-free installations can always use the original, equivalent function.
    """
    import ast
    import inspect
    import textwrap
    from types import FunctionType

    if real and _accelerator is None:
        return method
    if method.__closure__ or method.__globals__.get("r32") is not rounded:
        return method
    try:
        lines, first = inspect.getsourcelines(method)
    except (OSError, TypeError):
        return method

    class Native(ast.NodeTransformer):
        def visit_Call(self, node):
            self.generic_visit(node)
            match node.func:
                case ast.Name(id="r32") if len(node.args) == 1 and not node.keywords:
                    return node.args[0]
                case ast.Attribute(value=ast.Name(id="precision"), attr="power"):
                    if len(node.args) == 2 and not node.keywords:
                        base, exponent = node.args
                        return ast.copy_location(ast.BinOp(base, ast.Pow(), exponent), node)
                case ast.Attribute(value=ast.Name(id="precision"), attr=name) as attr:
                    if name in {"exp", "atan", "log", "sin", "log10"}:
                        # Call the same math function as the native branch above.
                        attr.value = ast.copy_location(
                            ast.Attribute(attr.value, "math", ast.Load()), attr.value
                        )
            return node

    ops = {ast.Add: "real_add", ast.Sub: "real_sub", ast.Mult: "real_mul", ast.Div: "real_div"}
    bindings = {}

    class Real(ast.NodeTransformer):
        @staticmethod
        def cast(node):
            return (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "r32"
                and len(node.args) == 1
                and not node.keywords
            )

        def operand(self, node):
            if self.cast(node):
                return node.args[0]
            if (
                isinstance(node, ast.Constant)
                and type(node.value) is float
                and single(node.value) == node.value
            ):
                return node
            return None

        def visit_Call(self, node):
            if not self.cast(node):
                return self.generic_visit(node)
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and type(arg.value) is float:
                return ast.copy_location(ast.Constant(single(arg.value)), node)
            if self.cast(arg):
                return self.visit(arg)
            if isinstance(arg, ast.BinOp) and type(arg.op) in ops:
                left, right = self.operand(arg.left), self.operand(arg.right)
                if left is not None and right is not None:
                    name = ops[type(arg.op)]
                    bindings[name] = getattr(_accelerator, name)
                    op = ast.copy_location(ast.Name(name, ast.Load()), node.func)
                    return ast.copy_location(
                        ast.Call(op, [self.visit(left), self.visit(right)], []), node
                    )
            return self.generic_visit(node)

    tree = ast.parse(textwrap.dedent("".join(lines)))
    function = tree.body[0]
    if not isinstance(function, ast.FunctionDef) or function.name != method.__name__:
        return method
    function.decorator_list = []
    if real:
        # Only fold expressions with explicit REAL operands and assignment.
        # Bind primitives locally, without modifying the source module.
        bindings["r32"] = _accelerator.rounded
        Real().visit(function)
        variables = set(method.__code__.co_varnames) | (set(method.__code__.co_names) - {"r32"})
        if variables.intersection(bindings):
            return method
        function.args.posonlyargs[:0] = [
            ast.copy_location(ast.arg(arg=name), function) for name in bindings
        ]
    else:
        Native().visit(function)
    ast.increment_lineno(tree, first - 1)
    module = compile(tree, method.__code__.co_filename, "exec")
    code = next(c for c in module.co_consts if getattr(c, "co_name", None) == method.__name__)
    native = FunctionType(code, method.__globals__, method.__name__, method.__defaults__)
    native.__kwdefaults__ = method.__kwdefaults__
    return partial(native, *bindings.values()) if real else native


def soil_kernel(method):
    """Select precision once per soil calculation instead of once per operand.

    Keep a single translation of each routine. Explicit single() calls required
    by both crops are preserved. Both paths can run without source or a compiler.
    """
    native = real = None

    @wraps(method)
    def dispatch(*args, **kwargs):
        nonlocal native, real
        if crop_real():
            if real is None:
                real = _native_kernel(method, real=True)
            return real(*args, **kwargs)
        if native is None:
            native = _native_kernel(method)
        return native(*args, **kwargs)

    return dispatch
