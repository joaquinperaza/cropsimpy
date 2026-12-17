/* Numerical primitives for the Python DSSAT port. The exponential uses the
 * same Arm optimized-routines algorithm and constants as crgro/_power.py.
 * Build without fast math or fused multiply-add. Each conversion to float
 * below represents an assignment to a Fortran REAL.
 *
 * Copyright (c) 2017-2019, Arm Limited.
 * Copyright (c) 2017-2018, Arm Limited.
 * SPDX-License-Identifier: MIT
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include "coeff.h"

#if FLT_RADIX != 2 || FLT_MANT_DIG != 24 || DBL_MANT_DIG != 53
#error "cropsimpy requires IEEE binary32 and binary64"
#endif
#if defined(__FAST_MATH__)
#error "Fast math changes the crop model"
#endif

static inline PyObject *as_real(PyObject *value)
{
    double input = PyFloat_CheckExact(value) ? PyFloat_AS_DOUBLE(value)
                                             : PyFloat_AsDouble(value);
    if (input == -1.0 && PyErr_Occurred()) {
        return NULL;
    }
    double result = (double)(float)input;
    if (PyFloat_CheckExact(value) && result == input) {
        return Py_NewRef(value);
    }
    return PyFloat_FromDouble(result);
}

/* Preserve the Python signatures, including the value= keyword. */
static inline int one_value(Py_ssize_t n, PyObject *kw)
{
    if (kw == NULL ? n == 1 :
        (n == 0 && PyTuple_GET_SIZE(kw) == 1 &&
         PyUnicode_CompareWithASCIIString(PyTuple_GET_ITEM(kw, 0), "value") == 0)) {
        return 1;
    }
    PyErr_SetString(PyExc_TypeError, "expected one argument named 'value'");
    return 0;
}

static PyObject *single(PyObject *module, PyObject *const *args, Py_ssize_t n, PyObject *kw)
{
    return one_value(n, kw) ? as_real(args[0]) : NULL;
}

static PyObject *rounded(PyObject *module, PyObject *value)
{
    /* Integer layer indices, flags and text fields must retain their types. */
    return PyFloat_Check(value) ? as_real(value) : Py_NewRef(value);
}

static inline float exp2_real(double logarithm)
{
    /* Python round() is nearest-even. Use the same reduction even when a
       third-party library changed the process floating-point rounding mode. */
    double scaled = logarithm * 32.0;
    int64_t index = (int64_t)floor(scaled);
    double fraction = scaled - (double)index;
    if (fraction > 0.5 || (fraction == 0.5 && (index & 1))) {
        ++index;
    }
    double z = logarithm - (double)index / 32.0;
    /* Shift an unsigned integer. Negative indices intentionally wrap. */
    uint64_t bits = exp_bits[(uint64_t)index & 31] + ((uint64_t)index << 47);
    double scale;
    memcpy(&scale, &bits, sizeof(scale));
    double correction = (exp_poly[0] * z + exp_poly[1]) * (z * z)
                        + (exp_poly[2] * z + 1.0);
    return (float)(scale * correction);
}

static PyObject *exp_real(PyObject *module, PyObject *const *args, Py_ssize_t n, PyObject *kw)
{
    if (!one_value(n, kw)) {
        return NULL;
    }
    double input = PyFloat_AsDouble(args[0]);
    if (input == -1.0 && PyErr_Occurred()) {
        return NULL;
    }
    double x = (float)input;
    if (isnan(x)) {
        return PyFloat_FromDouble(x);
    }
    if (x > 0x1.62e42ep6) {
        return PyFloat_FromDouble(INFINITY);
    }
    if (x < -0x1.9fe368p6) {
        return PyFloat_FromDouble(0.0);
    }
    return PyFloat_FromDouble(exp2_real(x * 0x1.71547652b82fep+0));
}

/* Match _power.pow_real for nonnegative soil response factors. The
   logarithm and exponential reductions use double, as in the Python port. */
static inline float positive_power(float x, float power)
{
    if (x == 0.0f) return 0.0f;
    if (!isfinite(x)) {
        return x;
    }
    int offset = 0;
    if (x < FLT_MIN) {
        x *= 0x1p23f;
        offset = -23;
    }
    uint32_t bits;
    memcpy(&bits, &x, sizeof(bits));
    int32_t shifted = (int32_t)bits - 0x3f330000;
    int exponent = (int)floor((double)shifted / 0x1p23);
    const double *entry = log_table[((uint32_t)shifted >> 19) & 15];
    double r = ldexp(x, -exponent) * entry[0] - 1.0;
    double sq = r * r;
    double hi = (log_poly[0] * r + log_poly[1]) * (sq * sq);
    double lo = (log_poly[2] * r + log_poly[3]) * sq
                + (log_poly[4] * r + (entry[1] + (exponent + offset)));
    double y = (hi + lo) * power;
    if (isnan(y)) return NAN;
    if (y >= 128.0) return INFINITY;
    if (y < -150.0) return 0.0f;
    return exp2_real(y);
}

static PyObject *pow_real(PyObject *module, PyObject *const *args, Py_ssize_t n)
{
    if (n != 2) {
        PyErr_SetString(PyExc_TypeError, "expected a base and an exponent");
        return NULL;
    }
    float x = (float)PyFloat_AsDouble(args[0]);
    if (PyErr_Occurred()) return NULL;
    float power = (float)PyFloat_AsDouble(args[1]);
    if (PyErr_Occurred()) return NULL;
    if (x < 0) {
        PyErr_SetString(PyExc_ValueError, "negative PODCOMP discriminant");
        return NULL;
    }
    /* The Python implementation also defines exception behavior for
       non-finite exponents and exponents outside the table reduction. */
    if (!isfinite(power) || fabsf(power) > 6.0f) Py_RETURN_NONE;
    return PyFloat_FromDouble(positive_power(x, power));
}

static inline int supported_table(PyObject *a, Py_ssize_t k)
{
    return (PyList_CheckExact(a) || PyTuple_CheckExact(a)) && Py_SIZE(a) > k;
}

static inline PyObject *item(PyObject *a, Py_ssize_t i)
{
    return PyList_CheckExact(a) ? PyList_GET_ITEM(a, i) : PyTuple_GET_ITEM(a, i);
}

static inline double real_value(PyObject *value)
{
    return (double)(float)PyFloat_AS_DOUBLE(value);
}

/* The Python implementation owns error handling, keyword binding, general
   sequences, and objects with user-defined conversions. Only direct reads
   of exact floats in one-based built-in tables use the fast path. */
static PyObject *tabex_python(PyObject *const *args, Py_ssize_t n, PyObject *kw)
{
    PyObject *utils = PyImport_ImportModule("cropsimpy.crops.utils");
    if (!utils) {
        return NULL;
    }
    PyObject *fn = PyObject_GetAttrString(utils, "_tabex_python");
    Py_DECREF(utils);
    if (!fn) {
        return NULL;
    }
    PyObject *result = PyObject_Vectorcall(fn, args, (size_t)n, kw);
    Py_DECREF(fn);
    return result;
}

static PyObject *tabex_real(PyObject *module, PyObject *const *args, Py_ssize_t n,
                            PyObject *kw)
{
    if (kw || n != 4 || !PyLong_CheckExact(args[3]) || !PyFloat_CheckExact(args[2])) {
        return tabex_python(args, n, kw);
    }
    Py_ssize_t k = PyLong_AsSsize_t(args[3]);
    if (k == -1 && PyErr_Occurred()) {
        PyErr_Clear();
        return tabex_python(args, n, kw);
    }
    PyObject *val = args[0], *arg = args[1];
    if (k < 2 || !supported_table(val, k) || !supported_table(arg, k)) {
        return tabex_python(args, n, kw);
    }
    double dummy = real_value(args[2]);
    Py_ssize_t j;
    for (j = 2; j < k; ++j) {
        PyObject *point = item(arg, j);
        if (!PyFloat_CheckExact(point)) {
            return tabex_python(args, n, kw);
        }
        if (dummy <= real_value(point)) {
            break;
        }
    }
    PyObject *x0 = item(arg, j - 1), *y0 = item(val, j - 1);
    PyObject *x1 = item(arg, j), *y1 = item(val, j);
    if (!PyFloat_CheckExact(x0) || !PyFloat_CheckExact(y0) ||
        !PyFloat_CheckExact(x1) || !PyFloat_CheckExact(y1)) {
        return tabex_python(args, n, kw);
    }
    double x = real_value(x0), y = real_value(y0);
    double dx = (float)(real_value(x1) - x);
    double dy = (float)(real_value(y1) - y);
    if (dx == 0.0) {
        return tabex_python(args, n, kw);
    }
    double distance = (float)(dummy - x);
    double product = (float)(distance * dy);
    double increment = (float)(product / dx);
    return PyFloat_FromDouble((float)(increment + y));
}

/* A soil kernel commonly evaluates r32(r32(left) op r32(right)).
   Keep all three rounding points but allocate only the result. Use the
   Python operators for integers, mixed types and division by zero. */
typedef PyObject *(*binary_operator)(PyObject *, PyObject *);

static PyObject *generic_binary(PyObject *const *args, binary_operator op)
{
    PyObject *left = rounded(NULL, args[0]);
    if (!left) return NULL;
    PyObject *right = rounded(NULL, args[1]);
    if (!right) {
        Py_DECREF(left);
        return NULL;
    }
    PyObject *result = op(left, right);
    Py_DECREF(left);
    Py_DECREF(right);
    if (!result) return NULL;
    PyObject *out = rounded(NULL, result);
    Py_DECREF(result);
    return out;
}

#define REAL_BINARY(name, symbol, fallback, valid)                              \
static PyObject *name(PyObject *module, PyObject *const *args, Py_ssize_t n)    \
{                                                                              \
    if (n != 2) {                                                              \
        PyErr_SetString(PyExc_TypeError, "expected two operands");             \
        return NULL;                                                           \
    }                                                                          \
    if (PyFloat_CheckExact(args[0]) && PyFloat_CheckExact(args[1])) {          \
        double left = real_value(args[0]), right = real_value(args[1]);        \
        if (valid) return PyFloat_FromDouble((float)(left symbol right));      \
    }                                                                          \
    return generic_binary(args, fallback);                                     \
}

REAL_BINARY(real_add, +, PyNumber_Add, 1)
REAL_BINARY(real_sub, -, PyNumber_Subtract, 1)
REAL_BINARY(real_mul, *, PyNumber_Multiply, 1)
REAL_BINARY(real_div, /, PyNumber_TrueDivide, right != 0.0)
#undef REAL_BINARY

/* One layer of Soil/GHG/diffusiv.for. Each intermediate is a REAL.
   Pass ordinary finite layers to the fused kernel. Return None for
   unsupported inputs so the reference implementation retains its errors. */
static inline float pore_power(float x)
{
    return positive_power(x, 0.5f * x + 1.16f);
}

static PyObject *diffusivity(PyObject *module, PyObject *const *args, Py_ssize_t n)
{
    if (n != 3) {
        PyErr_SetString(PyExc_TypeError, "expected water, drained upper limit and porosity");
        return NULL;
    }
    if (!PyFloat_CheckExact(args[0]) || !PyFloat_CheckExact(args[1])
            || !PyFloat_CheckExact(args[2])) Py_RETURN_NONE;
    float sw = (float)real_value(args[0]);
    float dul = (float)real_value(args[1]);
    float poros = (float)real_value(args[2]);
    if (!(0.0f <= sw && sw <= 1.0f && 0.0f < dul && dul < poros && poros <= 1.0f))
        Py_RETURN_NONE;
    float pores = poros - dul;
    if (pores >= 1.0f) Py_RETURN_NONE;
    float wet = sw / dul;
    float theta = sw;
    if (wet * 100.0f >= 100.0f) {
        float fraction = (sw - dul) / pores;
        theta = dul + (fraction < 1.0f ? fraction : 1.0f) * pores;
    }
    float free_water = theta > dul ? theta - dul : 0.0f;
    float air = theta < dul ? theta : dul;
    float dry = 1.0f - (wet < 1.0f ? wet : 1.0f);
    float tp1 = dry * dry;
    float tp2 = (dul - air) / (1.0f - pores);
    float tp3 = pore_power(tp2);
    float tp4 = 1.0f - pore_power(pores);
    float tp5 = pores - free_water;
    if (tp5 < 0.0f) Py_RETURN_NONE;
    float tp6 = pore_power(tp5);
    float filling = free_water / pores;
    float empty = 1.0f - (filling < 1.0f ? filling : 1.0f);
    float tp7 = empty * empty;
    float weight = tp1 * tp3 * tp4;
    float denominator = (1.e-6f + weight + tp5) - tp6;
    if (denominator == 0.0f) Py_RETURN_NONE;
    float tp8 = (weight * (tp5 - tp6) / denominator) * 1.e7f;
    float result = (tp8 > 0.0f ? tp8 : 0.0f) / 1.e7f + tp7 * tp6;
    return PyFloat_FromDouble(result > 0.0f ? result : 0.0f);
}

/* Inner CENTURY loops. As with the scalar Python routines the terms of
   each sum are consumed from left to right, including cancellation. */
static PyObject *sum_real(PyObject *module, PyObject *const *args, Py_ssize_t n)
{
    if (n < 1) {
        PyErr_SetString(PyExc_IndexError, "expected at least one term");
        return NULL;
    }
    if (n == 1) return Py_NewRef(args[0]);
    double value = PyFloat_AsDouble(args[0]);
    if (PyErr_Occurred()) return NULL;
    for (Py_ssize_t i = 1; i < n; i++) {
        double term = PyFloat_AsDouble(args[i]);
        if (PyErr_Occurred()) return NULL;
        value = (float)(value + term);
    }
    return PyFloat_FromDouble(value);
}

/* EFLOW_C: nitrogen carried with one carbon transfer, immobilized and
   mineralized. Keep the two distinct tests on the C:N threshold. */
static PyObject *eflow_real(PyObject *module, PyObject *const *args, Py_ssize_t n)
{
    if (n != 5) {
        PyErr_SetString(PyExc_TypeError, "expected five EFLOW_C arguments");
        return NULL;
    }
    float values[5];
    for (int i = 0; i < 5; i++) {
        values[i] = (float)PyFloat_AsDouble(args[i]);
        if (PyErr_Occurred()) return NULL;
    }
    float ac = values[0], ae = values[1], ceb = values[2];
    float cfab = values[3], co2fa = values[4];
    const float limit = 1.e-6f;
    if (ae < limit || cfab < limit || ac < limit || ceb < limit)
        return Py_BuildValue("(ddd)", 0.0, 0.0, 0.0);
    float efab = ae * (cfab / ac);
    float respired = co2fa < -98.0f ? 0.0f : ae * (co2fa / ac);
    float immob = 0.0f, miner = 0.0f;
    if (ceb > limit) {
        if (efab == 0.0f) {
            PyErr_SetString(PyExc_ZeroDivisionError, "float division by zero");
            return NULL;
        }
        if (cfab / efab > ceb) {
            immob = cfab / ceb - efab;
        } else {
            miner = efab - cfab / ceb;
            efab -= miner;
        }
    }
    return Py_BuildValue("(ddd)", efab, immob, miner + respired);
}

static PyMethodDef methods[] = {
    {"sum_real", (PyCFunction)(void (*)(void))sum_real, METH_FASTCALL,
     "Sum terms with sequential REAL assignments."},
    {"eflow_real", (PyCFunction)(void (*)(void))eflow_real, METH_FASTCALL,
     "CENTURY nutrient flow between two carbon pools."},
    {"diffusivity", (PyCFunction)(void (*)(void))diffusivity, METH_FASTCALL,
     "DayCent gas diffusivity of one soil layer."},
    {"real_add", (PyCFunction)(void (*)(void))real_add, METH_FASTCALL, NULL},
    {"real_sub", (PyCFunction)(void (*)(void))real_sub, METH_FASTCALL, NULL},
    {"real_mul", (PyCFunction)(void (*)(void))real_mul, METH_FASTCALL, NULL},
    {"real_div", (PyCFunction)(void (*)(void))real_div, METH_FASTCALL, NULL},
    {"single", (PyCFunction)(void (*)(void))single, METH_FASTCALL | METH_KEYWORDS,
     "Convert a number to Fortran REAL."},
    {"rounded", rounded, METH_O, "Round only floating-point fields."},
    {"exp_real", (PyCFunction)(void (*)(void))exp_real, METH_FASTCALL | METH_KEYWORDS,
     "REAL exponential for the reference DSSAT build."},
    {"pow_real", (PyCFunction)(void (*)(void))pow_real, METH_FASTCALL,
     "Nonnegative REAL power used in soil response functions."},
    {"tabex_real", (PyCFunction)(void (*)(void))tabex_real, METH_FASTCALL | METH_KEYWORDS,
     "Interpolate a one-based table using REAL operations."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "_cast", NULL, 0, methods
};

PyMODINIT_FUNC PyInit__cast(void)
{
    return PyModule_Create(&module);
}
