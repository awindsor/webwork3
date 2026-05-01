# Python/FastHTML Port

This side-by-side port lives in `webwork_fh/` and does not replace the existing
Perl/Mojolicious or Vue/Quasar code.

## Run Locally

Install dependencies:

```sh
uv sync --all-extras
```

Import the existing CSV sample data and start the FastHTML app:

```sh
uv run webwork-fh-import-sample --source t/db/sample_data --target data
uv run webwork-fh --data data --auth-db data/auth.db --port 8000
```

Open `http://127.0.0.1:8000/auth/login`.

FastHTML-auth creates a default admin account:

- username: `admin`
- password: `admin123`

When sample WebWork users are imported, the app also creates missing FastHTML-auth
accounts for them. Those development accounts use the username as the password
for convenience, for example `lisa` / `lisa`.

The WebWork course/user/role data is stored in YAML/JSONL files under `data/`.
Runtime files in `data/*.yml`, `data/*.jsonl`, and `data/*.db` are ignored by git.

## Renderer

The app delegates PG rendering to the existing Perl renderer. Configure it with:

```sh
WEBWORK_RENDERER_URL=http://localhost:3001/renderer/render-api
```

If the renderer is not running, problem pages still load but show a renderer
request error in the problem panel.
