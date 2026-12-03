from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
WEB_DEPLOY_SCRIPT = REPOSITORY_ROOT / "deploy" / "web.sh"


def test_spa_routes_load_before_authentication_refresh() -> None:
    source = WEB_DEPLOY_SCRIPT.read_text(encoding="utf-8")

    assert source.count("absolute_redirect off;") == 2
    assert source.count(r"try_files \$uri /index.html;") == 2
    assert "location @login_redirect" not in source
    assert r"return 302 /login?redirect=\$uri;" not in source
    # The remaining auth_request lives in the data-center endpoint generator,
    # not in either SPA location block.
    assert source.count("auth_request /_auth;") == 1

def test_ai_abr_is_proxied_under_prefixed_location() -> None:
    source = WEB_DEPLOY_SCRIPT.read_text(encoding="utf-8")

    assert "write_ai_abr_locations()" in source
    assert source.count("write_ai_abr_locations") == 3
    assert "location = /ai-abr" in source
    assert "return 301 /ai-abr/;" in source
    assert "location /ai-abr/" in source
    assert "proxy_pass http://127.0.0.1:$AI_ABR_PORT/;" in source
    assert r"proxy_set_header Upgrade \$http_upgrade;" in source
    assert r"proxy_set_header Connection \$connection_upgrade;" in source
    assert "proxy_read_timeout 3600s;" in source
    assert "map $http_upgrade $connection_upgrade" in source


def test_ai_abr_frontend_uses_configurable_base_path() -> None:
    vite = (REPOSITORY_ROOT / "apps/ai-abr/web/vite.config.ts").read_text(encoding="utf-8")
    api = (REPOSITORY_ROOT / "apps/ai-abr/web/src/lib/api.ts").read_text(encoding="utf-8")
    router = (REPOSITORY_ROOT / "apps/ai-abr/web/src/router.tsx").read_text(encoding="utf-8")

    assert "base: process.env.VITE_BASE_PATH || '/'" in vite
    assert "export function withBase(" in api
    assert "basepath" in router
