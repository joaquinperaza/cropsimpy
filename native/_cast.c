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
    /* Python round() is nearest-even. Use the same reduction even when a
       third-party library changed the process floating-point rounding mode. */
    double logarithm = x * 0x1.71547652b82fep+0;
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
    return PyFloat_FromDouble((float)(scale * correction));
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

static PyMethodDef methods[] = {
    {"single", (PyCFunction)(void (*)(void))single, METH_FASTCALL | METH_KEYWORDS,
     "Convert a number to Fortran REAL."},
    {"rounded", rounded, METH_O, "Round only floating-point fields."},
    {"exp_real", (PyCFunction)(void (*)(void))exp_real, METH_FASTCALL | METH_KEYWORDS,
     "REAL exponential for the reference DSSAT build."},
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
