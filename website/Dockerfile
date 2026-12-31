# The website of cropsimpy, https://cropsimpy.agronomia.uy: the documentation and the Web IDE.
#
# Build from the root of the repository:
#   docker build -f website/Dockerfile -t cropsimpy-docs .
#
# The site is static. The live examples of the documentation and the code of the Web IDE (/ide/)
# run in the reader's browser with Pyodide (Python compiled to WebAssembly) and the cropsimpy
# wheel built here. Python, its packages, the editors and the example files are all served from
# this image: nothing is loaded from another site and no code runs on the server.

ARG PYTHON_VERSION=3.13
ARG NODE_VERSION=20
ARG PYODIDE_VERSION=314.0.8
ARG CODEMIRROR_VERSION=5.65.21
ARG MONACO_VERSION=0.58.0
# Python packages the browser can import, besides the standard library and cropsimpy. Each is
# downloaded only when the code imports it.
ARG PYTHON_PACKAGES="numpy pandas matplotlib scipy jedi micropip tqdm"

# 1. Match the runtime's CPython headers, Emscripten release and wheel ABI. Update
#    these pins together with PYODIDE_VERSION. No target Python runs during compilation.
FROM emscripten/emsdk:5.0.3 AS wasm
ARG PYODIDE_VERSION
WORKDIR /src
RUN curl --fail --location --silent --show-error --retry 3 \
        "https://github.com/pyodide/pyodide/releases/download/${PYODIDE_VERSION}/xbuildenv-${PYODIDE_VERSION}.tar.gz" \
        -o xbuildenv.tar.gz \
 && echo "ba3ca1187b13dbb5d1210aa8c0ce10720ace512d64b174ef6432ce12983f9c37  xbuildenv.tar.gz" | sha256sum -c - \
 && tar -xzf xbuildenv.tar.gz xbuildenv/pyodide-root/cpython/installs/python-3.14.2/include
COPY native/ ./native/
RUN emcc -O3 -fno-fast-math -ffp-contract=off -fPIC -sSIDE_MODULE=2 \
        -sEXPORTED_FUNCTIONS=_PyInit__cast \
        -I xbuildenv/pyodide-root/cpython/installs/python-3.14.2/include/python3.14 \
        native/_cast.c -o _cast.cpython-314-wasm32-emscripten.so

FROM python:${PYTHON_VERSION}-slim AS package
WORKDIR /src
COPY pyproject.toml hatch_build.py README.md LICENSE NOTICE ./
COPY native ./native
COPY src ./src
COPY --from=wasm /src/_cast.cpython-314-wasm32-emscripten.so /tmp/
RUN CROPSIMPY_BUILD_NATIVE=0 pip wheel --no-cache-dir --disable-pip-version-check --no-deps --wheel-dir /wheel . \
 && CROPSIMPY_NATIVE_FILE=/tmp/_cast.cpython-314-wasm32-emscripten.so \
    CROPSIMPY_NATIVE_TAG=cp314-cp314-pyemscripten_2026_0_wasm32 \
    pip wheel --no-cache-dir --disable-pip-version-check --no-deps --wheel-dir /wheel .

# Export both wheels without building the documentation or fetching browser dependencies:
#   docker build -f website/Dockerfile --target web-wheels --output type=local,dest=dist .
FROM scratch AS web-wheels
COPY --from=package /wheel/ /

# The API reference is generated from the docstrings.
FROM python:${PYTHON_VERSION}-slim AS site
RUN pip install --no-cache-dir --disable-pip-version-check \
        zensical==0.1.6 mkdocstrings-python==2.0.11 mkdocs-api-autonav==0.4.0
WORKDIR /src
COPY pyproject.toml README.md LICENSE NOTICE zensical.toml ./
COPY src ./src
COPY docs ./docs
COPY website/griffe_comments.py website/build_reference.py ./website/
COPY website/ide/examples/ ./website/ide/examples/
# FileX treatments for the generated example summaries.
COPY desktop/examples.txt ./desktop/
COPY tests/data/inputs/KSAS8101.WHX tests/data/inputs/IEBR8201.BAX tests/data/inputs/UFGA8201.MZX ./tests/data/inputs/
COPY tests/data/soybean/CLMO8501/CLMO8501.SBX ./tests/data/soybean/CLMO8501/
COPY tests/data/canola/NOTH1201/NOTH1201.CNX ./tests/data/canola/NOTH1201/
# The catalog uses the exact genotype files distributed below.
COPY tests/data/inputs/WHCER048.CUL tests/data/inputs/WHCER048.ECO \
     tests/data/inputs/WHAPS048.CUL tests/data/inputs/WHAPS048.ECO \
     tests/data/inputs/WHCRP048.CUL tests/data/inputs/WHCRP048.ECO \
     tests/data/inputs/BACER048.CUL tests/data/inputs/BACER048.ECO \
     tests/data/inputs/BACRP048.CUL tests/data/inputs/BACRP048.ECO \
     tests/data/inputs/MZCER048.CUL tests/data/inputs/MZCER048.ECO \
     tests/data/inputs/MZIXM048.CUL \
     tests/data/inputs/SBGRO048.CUL tests/data/inputs/SBGRO048.ECO \
     tests/data/inputs/CNGRO048.CUL tests/data/inputs/CNGRO048.ECO ./tests/data/inputs/
COPY tests/data/inputs/ITHY8001.SGX tests/data/inputs/SGCER048.CUL tests/data/inputs/SGCER048.ECO ./tests/data/inputs/
COPY tests/data/inputs/DTSP8502.RIX tests/data/inputs/RICER048.CUL ./tests/data/inputs/
COPY tests/data/inputs/JKBG1101.RYX tests/data/inputs/RYCER048.CUL tests/data/inputs/RYCER048.ECO ./tests/data/inputs/
COPY tests/data/inputs/mzixm_corrected/MZIXM048.ECO ./tests/data/inputs/mzixm_corrected/
COPY website/overrides ./website/overrides
RUN mkdir -p /reference \
 && python website/build_reference.py /reference \
 && zensical build --clean --strict

# 2. What runs in the browser: Python and its packages, the editors, the wheel, the session code
#    and the example files.
FROM node:${NODE_VERSION}-alpine AS runtime
ARG PYODIDE_VERSION
ARG CODEMIRROR_VERSION
ARG MONACO_VERSION
ARG PYTHON_PACKAGES
WORKDIR /runtime
RUN npm pack --silent pyodide@${PYODIDE_VERSION} codemirror@${CODEMIRROR_VERSION} \
        monaco-editor@${MONACO_VERSION} \
 && mkdir pyodide codemirror monaco \
 && tar xzf pyodide-${PYODIDE_VERSION}.tgz -C pyodide --strip-components=1 \
        package/pyodide.mjs package/pyodide.asm.mjs \
        package/pyodide.asm.wasm package/python_stdlib.zip package/pyodide-lock.json \
 && tar xzf codemirror-${CODEMIRROR_VERSION}.tgz -C codemirror --strip-components=1 \
        package/lib/codemirror.js package/lib/codemirror.css \
        package/mode/python/python.js package/LICENSE \
 && mkdir /tmp/monaco && tar xzf monaco-editor-${MONACO_VERSION}.tgz -C /tmp/monaco --strip-components=1 \
 && mv /tmp/monaco/min/vs /tmp/monaco/LICENSE /tmp/monaco/ThirdPartyNotices.txt monaco/ \
 && cp monaco/vs/assets/editor.worker-*.js monaco/editor.worker.js \
 && rm -rf /tmp/monaco \
 && rm ./*.tgz
COPY website/fetch_packages.mjs /build/
RUN node /build/fetch_packages.mjs pyodide ${PYODIDE_VERSION} ${PYTHON_PACKAGES}
COPY --from=web-wheels / ./
COPY --from=site /reference/ ./
COPY website/runtime/ ./
COPY tests/data/inputs/KSAS8101.WHX tests/data/inputs/KSAS8101.WTH tests/data/inputs/KSAS8201.WTH \
     tests/data/inputs/KSAS8101.WHA tests/data/inputs/KSAS8101.WHT \
     tests/data/inputs/SOIL.SOL \
     tests/data/inputs/WHCER048.CUL tests/data/inputs/WHCER048.ECO tests/data/inputs/WHCER048.SPE \
     tests/data/inputs/WHAPS048.CUL tests/data/inputs/WHAPS048.ECO tests/data/inputs/WHAPS048.SPE \
     tests/data/inputs/WHCRP048.CUL tests/data/inputs/WHCRP048.ECO tests/data/inputs/WHCRP048.SPE \
     tests/data/inputs/IEBR8201.BAX tests/data/inputs/IEBR8201.BAA \
     tests/data/inputs/IEBR8201.WTH tests/data/inputs/IEBR8301.WTH \
     tests/data/inputs/IB.SOL \
     tests/data/inputs/BACER048.CUL tests/data/inputs/BACER048.ECO tests/data/inputs/BACER048.SPE \
     tests/data/inputs/BACRP048.CUL tests/data/inputs/BACRP048.ECO tests/data/inputs/BACRP048.SPE \
     tests/data/inputs/UFGA8201.MZX tests/data/inputs/UFGA8201.MZA tests/data/inputs/UFGA8201.MZT \
     tests/data/inputs/UFGA8201.WTH tests/data/inputs/MZ.SOL \
     tests/data/inputs/MZCER048.CUL tests/data/inputs/MZCER048.ECO tests/data/inputs/MZCER048.SPE \
     tests/data/inputs/MZIXM048.CUL tests/data/inputs/mzixm_corrected/MZIXM048.ECO tests/data/inputs/MZIXM048.SPE \
     tests/data/soybean/CLMO8501/CLMO8501.SBX tests/data/soybean/CLMO8501/CLMO8501.SBA \
     tests/data/soybean/CLMO8501/CLMO8501.SBT tests/data/inputs/soybean/Weather/CLMO8501.WTH \
     tests/data/inputs/SBGRO048.CUL tests/data/inputs/SBGRO048.ECO tests/data/inputs/SBGRO048.SPE \
     tests/data/canola/NOTH1201/NOTH1201.CNX tests/data/inputs/canola/Weather/NOTH1201.WTH \
     tests/data/inputs/canola/Soil/NO.SOL \
     tests/data/inputs/CNGRO048.CUL tests/data/inputs/CNGRO048.ECO tests/data/inputs/CNGRO048.SPE \
     ./files/
COPY tests/data/inputs/soybean/Soil/SOIL.SOL ./files/SB.SOL
COPY tests/data/inputs/ITHY8001.SGX tests/data/inputs/ITHY8001.SGA tests/data/inputs/ITHY8001.SGT tests/data/inputs/ITHY8001.WTH tests/data/inputs/CERES-SG.SOL tests/data/inputs/SGCER048.CUL tests/data/inputs/SGCER048.ECO tests/data/inputs/SGCER048.SPE ./files/
COPY tests/data/inputs/DTSP8502.RIX tests/data/inputs/DTSP8502.RIA tests/data/inputs/DTSP8502.RIT tests/data/inputs/DTSP8501.WTH tests/data/inputs/CERES-RI.SOL tests/data/inputs/RICER048.CUL tests/data/inputs/RICER048.SPE ./files/
COPY tests/data/inputs/JKBG1101.RYX tests/data/inputs/JKBG1101.RYA tests/data/inputs/JKBG1101.RYT tests/data/inputs/BSJK1001.WTH tests/data/inputs/BSJK1101.WTH tests/data/inputs/JK.SOL tests/data/inputs/RYCER048.CUL tests/data/inputs/RYCER048.ECO tests/data/inputs/RYCER048.SPE ./files/
COPY website/data/ ./files/
COPY desktop/package.json /build/ide-package.json
RUN node -e 'const fs = require("fs"); fs.writeFileSync("runtime.json", JSON.stringify({ \
        ideVersion: require("/build/ide-package.json").version, \
        reference: fs.readdirSync(".").find((name) => name.startsWith("cropy-reference-")), \
        pyodide: process.argv[1], \
        wheel: fs.readdirSync(".").find((name) => name.endsWith("-py3-none-any.whl")), \
        wasmWheel: fs.readdirSync(".").find((name) => name.endsWith("_wasm32.whl")), \
        packages: process.argv[2].split(" "), \
        files: fs.readdirSync("files").sort() }, null, 2) + "\n")' \
        ${PYODIDE_VERSION} "${PYTHON_PACKAGES}"
RUN printf "%s\n" \
        "Third-party software and data served from this folder" \
        "" \
        "pyodide/     Pyodide ${PYODIDE_VERSION}, Mozilla Public License 2.0, https://github.com/pyodide/pyodide," \
        "             with packages from its distribution, each under its own license" \
        "             (numpy, pandas, matplotlib, scipy, jedi, micropip, tqdm and their dependencies)" \
        "monaco/      Monaco Editor ${MONACO_VERSION}, MIT License (see monaco/LICENSE), https://github.com/microsoft/monaco-editor" \
        "codemirror/  CodeMirror ${CODEMIRROR_VERSION}, MIT License (see codemirror/LICENSE), https://codemirror.net/5/" \
        "files/       Example inputs from DSSAT, https://github.com/DSSAT/dssat-csm-os and https://github.com/DSSAT/dssat-csm-data" \
        > THIRD-PARTY.txt

# 3. Every example, of the documentation and of the Web IDE, is run once with what the browser
#    gets. The image is not built if one of them fails.
FROM runtime AS check
COPY website/test_examples.mjs /check/
COPY docs /check/docs
COPY website/ide/examples /check/ide-examples
COPY website/ide/*.js /check/ide-scripts/
RUN for script in /check/ide-scripts/*.js; do \
        node --input-type=module --check < "$script" || { echo "Syntax error in $script"; exit 1; }; \
    done
RUN node /check/test_examples.mjs /runtime /check/docs /check/ide-examples \
 && echo "All examples ran when this image was built." > /check/passed.txt

# 4. The web server.
FROM nginx:stable-alpine
COPY website/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=site /src/site/ /usr/share/nginx/html/
COPY --from=runtime /runtime/ /usr/share/nginx/html/_runtime/
COPY website/ide/ /usr/share/nginx/html/ide/
COPY --from=check /check/passed.txt /usr/share/nginx/html/_runtime/
EXPOSE 8080
