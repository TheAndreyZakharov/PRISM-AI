#!/bin/bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/project_env.sh"
cd "$PRISM_ROOT"

if [[ "${1:-}" != --acceptance ]]; then
    echo "The complete release requires the approved model bundle from D6 and the verified stage-specific inference service." >&2
    echo "Expected model manifest: ml/artifacts/approved/manifest.json" >&2
    echo "Independent acceptance build: bash scripts/build_macos.sh --acceptance RUN_ID" >&2
    exit 2
fi
prism_build_id="${2:-}"
if [[ $# != 2 || ! "$prism_build_id" =~ ^[A-Za-z0-9][A-Za-z0-9_-]{0,55}$ ]]; then
    echo "Supply a new acceptance run ID containing only ASCII letters, digits, hyphens or underscores." >&2
    exit 2
fi
scripts/check_env.sh
uv lock --check
if [[ ! -x .venv/bin/pyinstaller ]]; then
    echo "Install the locked project packaging group with uv sync --locked --inexact --group packaging." >&2
    exit 2
fi

prism_destination="$PRISM_ROOT/dist/acceptance/$prism_build_id"
if [[ -e "$prism_destination" || -L "$prism_destination" ]]; then
    echo "That acceptance run already exists. Choose a new run ID to retain both builds." >&2
    exit 2
fi
mkdir -p "$PRISM_ROOT/.local/build" "$PRISM_ROOT/dist/acceptance"
prism_work="$(mktemp -d "$PRISM_ROOT/.local/build/macos.$prism_build_id.XXXXXX")"
prism_ocr="$PRISM_ROOT/downloads/native/tesseract/tessdata-fast-4.1.0"
prism_encoder="$(.venv/bin/python - <<'PY'
from alembic.config import Config
from alembic.script import ScriptDirectory
from ml.text.embeddings import CONFIG, read_yaml, verify_model
from services.api.importing.ocr import PROJECT_TESSDATA, verify_language_packs
from services.api.readiness import DATABASE_REVISION

if ScriptDirectory.from_config(Config("alembic.ini")).get_current_head() != DATABASE_REVISION:
    raise SystemExit("The database migrations do not match the declared version.")
verify_language_packs(PROJECT_TESSDATA)
print(verify_model(read_yaml(CONFIG))["local_directory"])
PY
)"

unset APPLE_SIGNING_IDENTITY APPLE_CERTIFICATE APPLE_CERTIFICATE_PASSWORD APPLE_ID APPLE_PASSWORD
unset APPLE_TEAM_ID APPLE_API_ISSUER APPLE_API_KEY APPLE_API_KEY_PATH APPLE_API_PRIVATE_KEY
npm run tauri --workspace @prism-ai/desktop -- build --bundles app --ci -- --locked

.venv/bin/pyinstaller     --noconfirm --onedir --name prism-api --target-arch arm64     --paths "$PRISM_ROOT" --workpath "$prism_work/work" --specpath "$prism_work"     --distpath "$prism_work/frozen"     --add-data "$PRISM_ROOT/alembic.ini:."     --add-data "$PRISM_ROOT/services/api/db/migrations:services/api/db/migrations"     --add-data "$PRISM_ROOT/data/config/text_embedding_v1.yml:data/config"     --add-data "$PRISM_ROOT/data/config/stage_features_v1.yml:data/config"     --add-data "$PRISM_ROOT/.local/d3/e5/acquisition.json:.local/d3/e5"     --add-data "$prism_ocr/eng.traineddata:tessdata"     --add-data "$prism_ocr/rus.traineddata:tessdata"     --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl     --hidden-import uvicorn.lifespan.on --hidden-import sqlalchemy.dialects.sqlite.pysqlite     --hidden-import transformers.models.xlm_roberta.modeling_xlm_roberta     --hidden-import transformers.models.xlm_roberta.tokenization_xlm_roberta     --copy-metadata torch --copy-metadata transformers --copy-metadata sentencepiece     --exclude-module pytest --exclude-module IPython --exclude-module tensorflow     --exclude-module torchvision --exclude-module torchaudio --exclude-module matplotlib     --exclude-module sklearn --exclude-module pandas --exclude-module pyarrow     --exclude-module lightgbm --exclude-module catboost --exclude-module xgboost     "$PRISM_ROOT/services/api/standalone.py"
.venv/bin/pyinstaller     --noconfirm --onedir --name prism-api --target-arch arm64     --paths "$PRISM_ROOT" --workpath "$prism_work/work" --specpath "$prism_work"     --distpath "$prism_work/frozen"     --add-data "$PRISM_ROOT/alembic.ini:."     --add-data "$PRISM_ROOT/services/api/db/migrations:services/api/db/migrations"     --add-data "$PRISM_ROOT/data/config/text_embedding_v1.yml:data/config"     --add-data "$PRISM_ROOT/data/config/stage_features_v1.yml:data/config"     --add-data "$PRISM_ROOT/.local/d3/e5/acquisition.json:.local/d3/e5"     --add-data "$prism_ocr/eng.traineddata:tessdata"     --add-data "$prism_ocr/rus.traineddata:tessdata"     --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl     --hidden-import uvicorn.lifespan.on --hidden-import sqlalchemy.dialects.sqlite.pysqlite     --hidden-import transformers.models.xlm_roberta.modeling_xlm_roberta     --collect-data kernels     --copy-metadata torch --copy-metadata transformers --copy-metadata sentencepiece     --exclude-module pytest --exclude-module IPython --exclude-module tensorflow     --exclude-module torchvision --exclude-module torchaudio --exclude-module matplotlib     --exclude-module sklearn --exclude-module pandas --exclude-module pyarrow     --exclude-module lightgbm --exclude-module catboost --exclude-module xgboost     "$PRISM_ROOT/services/api/standalone.py"
.venv/bin/pyinstaller     --noconfirm --onedir --name prism-api --target-arch arm64     --paths "$PRISM_ROOT" --workpath "$prism_work/work" --specpath "$prism_work"     --distpath "$prism_work/frozen"     --add-data "$PRISM_ROOT/alembic.ini:."     --add-data "$PRISM_ROOT/services/api/db/migrations:services/api/db/migrations"     --add-data "$PRISM_ROOT/data/config/text_embedding_v1.yml:data/config"     --add-data "$PRISM_ROOT/data/config/metric_definitions.yml:data/config"     --add-data "$PRISM_ROOT/.local/d3/e5/acquisition.json:.local/d3/e5"     --add-data "$prism_ocr/eng.traineddata:tessdata"     --add-data "$prism_ocr/rus.traineddata:tessdata"     --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl     --hidden-import uvicorn.lifespan.on --hidden-import sqlalchemy.dialects.sqlite.pysqlite     --hidden-import transformers.models.xlm_roberta.modeling_xlm_roberta     --hidden-import transformers.models.xlm_roberta.tokenization_xlm_roberta     --copy-metadata torch --copy-metadata transformers --copy-metadata sentencepiece     --exclude-module pytest --exclude-module IPython --exclude-module tensorflow     --exclude-module torchvision --exclude-module torchaudio --exclude-module matplotlib     --exclude-module sklearn --exclude-module pandas --exclude-module pyarrow     --exclude-module lightgbm --exclude-module catboost --exclude-module xgboost     "$PRISM_ROOT/services/api/standalone.py"
.venv/bin/pyinstaller     --noconfirm --onedir --name prism-api --target-arch arm64     --paths "$PRISM_ROOT" --workpath "$prism_work/work" --specpath "$prism_work"     --distpath "$prism_work/frozen"     --add-data "$PRISM_ROOT/alembic.ini:."     --add-data "$PRISM_ROOT/services/api/db/migrations:services/api/db/migrations"     --add-data "$PRISM_ROOT/data/config/text_embedding_v1.yml:data/config"     --add-data "$PRISM_ROOT/data/config/quality_labels_v1.yml:data/config"     --add-data "$PRISM_ROOT/.local/d3/e5/acquisition.json:.local/d3/e5"     --add-data "$prism_ocr/eng.traineddata:tessdata"     --add-data "$prism_ocr/rus.traineddata:tessdata"     --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl     --hidden-import uvicorn.lifespan.on --hidden-import sqlalchemy.dialects.sqlite.pysqlite     --hidden-import transformers.models.xlm_roberta.modeling_xlm_roberta     --hidden-import transformers.models.xlm_roberta.tokenization_xlm_roberta     --copy-metadata torch --copy-metadata transformers --copy-metadata sentencepiece     --exclude-module pytest --exclude-module IPython --exclude-module tensorflow     --exclude-module torchvision --exclude-module torchaudio --exclude-module matplotlib     --exclude-module sklearn --exclude-module pandas --exclude-module pyarrow     --exclude-module lightgbm --exclude-module catboost --exclude-module xgboost     "$PRISM_ROOT/services/api/standalone.py"

prism_staged="$prism_work/acceptance"
mkdir "$prism_staged"
prism_app="$prism_staged/PRISM-AI.app"
/usr/bin/ditto "$PRISM_ROOT/target/release/bundle/macos/PRISM-AI.app" "$prism_app"
prism_runtime="$prism_app/Contents/Resources/runtime"
mkdir -p "$prism_app/Contents/Resources"
mv "$prism_work/frozen/prism-api" "$prism_runtime"
prism_encoder_target="$prism_runtime/_internal/$prism_encoder"
mkdir -p "$prism_encoder_target"
.venv/bin/python - "$prism_encoder" "$prism_encoder_target" <<'PY'
import json
import subprocess
import sys
from pathlib import Path

source, destination = map(Path, sys.argv[1:])
receipt = json.loads(Path(".local/d3/e5/acquisition.json").read_text())
for name in receipt["files"]:
    subprocess.run(["/bin/cp", "-c", source / name, destination / name], check=True)
PY
/usr/bin/codesign --force --deep --sign - --timestamp=none "$prism_app"
/usr/bin/codesign --verify --deep --strict "$prism_app"
.venv/bin/python -m scripts.bundle_manifest "$prism_app" "$prism_staged/manifest.json"
mv "$prism_staged" "$prism_destination"
printf '%s\n' "$prism_destination/PRISM-AI.app"
