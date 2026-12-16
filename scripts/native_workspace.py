"""Launch the loopback HIS UI and the HIS AI chat service."""

import argparse
import json
import os
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def loopback_address() -> tuple[int, str]:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    return port, f"http://127.0.0.1:{port}"


def demo_environment() -> dict[str, str]:
    """The parent environment without AI, model, ASP.NET or Python settings; each child gets only what it needs."""
    prefixes = ("AI_", "ASPNETCORE_", "GEMINI_", "KESTREL__", "PYTHON", "UVICORN_", "VITE_")
    return {key: value for key, value in os.environ.items()
            if not key.upper().startswith(prefixes) and key.upper() != "GOOGLE_API_KEY"}


# Settings the AI service needs from the operator's environment, passed through by name only.
# AI_WORKSPACE_SECRET must stay the same across restarts, or API keys saved in AI Admin can no longer be decrypted.
LANGUAGE_SETTINGS = (
    "AI_WORKSPACE_SECRET", "AI_WORKSPACE_DB_PATH",
    "AI_EMBEDDING_URL", "AI_EMBEDDING_MODEL", "AI_EMBEDDING_API_KEY", "AI_EMBEDDING_CACHE_PATH", "AI_SEMANTIC_WEIGHT",
    "AI_SPEECH_URL", "AI_SPEECH_URL_HI", "AI_TRANSLATION_URL",
)


def language_settings(environ: Mapping[str, str]) -> dict[str, str]:
    """The non-empty workspace, embedding and speech settings to hand to the AI service."""
    return {name: environ[name] for name in LANGUAGE_SETTINGS if environ.get(name)}


@contextmanager
def service(command: list[str], cwd: Path, env: dict[str, str], log: Path) -> Iterator[subprocess.Popen[bytes]]:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with log.open("wb") as output:
        process = subprocess.Popen(command, cwd=cwd, env=env, stdout=output, stderr=subprocess.STDOUT,
                                   creationflags=flags)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def wait_for_ready(client: httpx.Client, url: str, process: subprocess.Popen[bytes], name: str,
                   startup_log: Path | None = None) -> None:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and process.poll() is None:
        try:
            if client.get(url, timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    detail = startup_log.read_text(encoding="utf-8", errors="replace")[-1500:] if startup_log else ""
    raise RuntimeError(f"The {name} did not start on loopback. {detail}".rstrip())


def run(his_port: int, frontend_port: int, report: Path, check: bool) -> None:
    his_url = f"http://127.0.0.1:{his_port}"
    web = f"http://localhost:{frontend_port}/GWSNHIS/"
    frontend = (ROOT.parent / "HIS_Frontend").resolve()
    vite = frontend / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file():
        raise RuntimeError("Install the locked HIS_Frontend dependencies before launching the workspace.")
    env = demo_environment()
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    answer_provider = os.environ.get("AI_NATIVE_ANSWER_PROVIDER", "private")
    if answer_provider not in ("private", "gemini") or (answer_provider == "gemini" and not key):
        raise ValueError("Set GEMINI_API_KEY when AI_NATIVE_ANSWER_PROVIDER is gemini.")
    private_port = int(os.environ["AI_MODEL_PORT"]) if os.environ.get("AI_MODEL_PORT") else None
    if private_port is not None and not 1 <= private_port <= 65535:
        raise ValueError("AI_MODEL_PORT must be a loopback port between 1 and 65535.")
    model_concurrency = int(os.environ.get("AI_NATIVE_MODEL_CONCURRENCY", "1"))
    if not 1 <= model_concurrency <= 16:
        raise ValueError("AI_NATIVE_MODEL_CONCURRENCY must be between 1 and 16.")
    private_env = {"AI_MODEL_PORT": str(private_port), "AI_MODEL_ID": os.environ.get("AI_MODEL_ID", "local-his"),
                   "AI_NATIVE_MODEL_CONCURRENCY": str(model_concurrency)} if private_port else {}
    # Private GPU model server on the hospital network (OpenAI-compatible chat completions with tool calling).
    private_env |= {name: os.environ[name] for name in ("AI_MODEL_BASE_URL", "AI_MODEL_API_KEY", "AI_MODEL_ID",
                                                        "AI_AGENT_MODEL_TIMEOUT") if os.environ.get(name)}
    workflow_path = os.environ.get("AI_NATIVE_WORKFLOW_CATALOG")
    workflow_env = {"AI_NATIVE_WORKFLOW_CATALOG": str(Path(workflow_path).resolve())} if workflow_path else {}
    python = sys.executable
    imports = {}
    if os.name == "nt" and sys.prefix != sys.base_prefix:
        python = str(Path(sys.base_prefix) / "python.exe")
        imports = {"PYTHONPATH": sysconfig.get_path("purelib")}

    with (
        tempfile.TemporaryDirectory(prefix="his-ai-native-workspace-") as directory,
        httpx.Client(trust_env=False, timeout=12, follow_redirects=False,
                     limits=httpx.Limits(max_keepalive_connections=0)) as client,
    ):
        state = Path(directory)
        if client.get(his_url + "/swagger/v1/swagger.json").status_code != 200:
            raise RuntimeError("The native HIS Swagger endpoint did not respond successfully.")
        if client.get(his_url + "/api/User/getUserRoles", params={"branchId": 1}).status_code != 401:
            raise RuntimeError("The native HIS role endpoint did not challenge an anonymous request.")
        if private_port and client.get(f"http://127.0.0.1:{private_port}/health").status_code != 200:
            raise RuntimeError("The configured private model is not ready on loopback.")
        model_port, model_url = loopback_address()
        if frontend_port == model_port:
            raise RuntimeError("The workspace frontend and language service must use different ports.")
        released_command = [python, "-s", "-m", "uvicorn", "his_ai.native_workspace:from_environment", "--factory",
                            "--host", "127.0.0.1", "--port", str(model_port), "--no-access-log"]
        with (
            service(released_command, ROOT,
                    env | imports | private_env | workflow_env | language_settings(os.environ) | {
                        "AI_NATIVE_HIS_PORT": str(his_port),
                        "AI_NATIVE_FRONTEND_PORT": str(frontend_port),
                        "AI_NATIVE_MODEL_CONCURRENCY": str(model_concurrency),
                    } | {
                        name: os.environ[name] for name in ("AI_NATIVE_MODEL_QUEUE", "AI_NATIVE_MODEL_QUEUE_WAIT")
                        if os.environ.get(name)
                    } | {
                        "GEMINI_API_KEY": key,
                        "GEMINI_MODEL": model,
                        "AI_NATIVE_ANSWER_PROVIDER": answer_provider,
                    }, state / "language.log") as language,
            service(["node", str(vite), "--mode", "his-ai"], frontend, env | {
                "HIS_AI_DEV_FRONTEND_PORT": str(frontend_port), "HIS_AI_DEV_API_PORT": str(his_port),
                "HIS_AI_DEV_AGENT_PORT": str(model_port), "HIS_AI_DEV_CACHE_DIR": str(state / "vite-cache"),
                "HIS_AI_DEV_GEMINI": "1" if key else "0",
            } | (
                # .NET HIS.AI gateway (HIS.AI/src/HIS.AI.Gateway): the panel tries it first when this is set
                {"HIS_AI_DEV_GATEWAY_PORT": os.environ["HIS_AI_DEV_GATEWAY_PORT"]} if os.environ.get("HIS_AI_DEV_GATEWAY_PORT") else {}
            ), state / "frontend.log") as browser,
        ):
            wait_for_ready(client, web, browser, "native HIS frontend", state / "frontend.log")
            wait_for_ready(client, model_url + "/health/ready", language, "HIS workspace language service")
            workflow_release = client.get(model_url + "/health/ready").json()["workflowRelease"]
            if client.get(web + "api/User/getUserRoles", params={"branchId": 1}).status_code != 401:
                raise RuntimeError("The same-origin HIS proxy did not preserve the authentication challenge.")
            chat = client.post(web + "_his-ai/workspace/chat", json={"branchId": 1, "roleId": 1, "query": "help"})
            if chat.status_code != 401:
                raise RuntimeError("The chat route did not challenge an anonymous request.")
            with report.open("x", encoding="utf-8") as output:
                json.dump({"scope": "local native HIS", "frontend": web, "api": f"http://localhost:{his_port}",
                           "native_role_challenge": 401, "chat_challenge": 401,
                           "gemini_configured": bool(key), "answer_provider": answer_provider, "private_model_port": private_port,
                           "private_model_concurrency": model_concurrency if private_port else None,
                           "workflow_release": workflow_release, "frontend_mode": "his-ai"}, output, indent=2)
                output.write("\n")
            print(f"Native HIS and workspace assistant ready at {web}", flush=True)
            if check:
                return
            while browser.poll() is None and language.poll() is None:
                time.sleep(1)
            raise RuntimeError("A native workspace process stopped.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--his-port", type=int, default=5257)
    parser.add_argument("--frontend-port", type=int, default=5173)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if not all(1 <= port <= 65535 for port in (args.his_port, args.frontend_port)) or args.his_port == args.frontend_port:
        parser.error("Use distinct, valid native HIS and frontend ports.")
    if args.report.exists() or not args.report.parent.is_dir():
        parser.error("Provide a new report path inside an existing folder.")
    try:
        run(args.his_port, args.frontend_port, args.report, args.check)
    except KeyboardInterrupt:
        return 130
    except (RuntimeError, OSError, ValueError, httpx.HTTPError) as error:
        print(f"Native workspace unavailable. {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
