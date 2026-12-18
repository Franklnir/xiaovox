#!/usr/bin/env bash
set -euo pipefail

echo "=========================================================="
echo "  XiaoVox - macOS & Linux Full 1-Command Installer"
echo "=========================================================="

# Detect whether running locally inside the repo or remotely via `curl ... | bash`
REPO_ROOT="$(pwd)"
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    CANDIDATE_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
    if [ -f "${CANDIDATE_ROOT}/pyproject.toml" ]; then
        REPO_ROOT="${CANDIDATE_ROOT}"
    fi
fi

if [ ! -f "${REPO_ROOT}/pyproject.toml" ]; then
    REPO_URL="${XIAOVOX_REPO_URL:-https://github.com/Franklnir/xiaovox.git}"
    TARGET_DIR="$(pwd)/xiaovox"
    if [ ! -d "${TARGET_DIR}" ]; then
        if ! command -v git >/dev/null 2>&1; then
            echo "[ERROR] git is required for remote installation." >&2
            exit 1
        fi
        echo "[0/6] Cloning XiaoVox into ${TARGET_DIR}..."
        git clone "${REPO_URL}" "${TARGET_DIR}"
    fi
    REPO_ROOT="${TARGET_DIR}"
fi
cd "${REPO_ROOT}"

OS_NAME="$(uname -s)"
echo "[0/6] Detected OS: ${OS_NAME}"

# 1. Ensure uv is installed
if ! command -v uv >/dev/null 2>&1; then
    echo "[1/6] Installing uv package manager..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="${HOME}/.local/bin:${HOME}/.cargo/bin:${PATH}"
else
    echo "[1/6] uv detected: $(uv --version)"
fi

# 2. Sync full Python environment, GUI, Wake Word, CLI-Anything & all 67 MCP tools
echo "[2/6] Installing full XiaoVox environment (GUI, Wake Word, CLI-Anything, 67 MCP tools)..."
uv sync --extra gui

# 3. Install global `xiaovox` command into ~/.local/bin (persists across reboots)
echo "[3/6] Installing global 'xiaovox' command into ~/.local/bin..."
mkdir -p "${HOME}/.local/bin"
SHIM_PATH="${HOME}/.local/bin/xiaovox"
cat > "${SHIM_PATH}" <<EOF
#!/usr/bin/env bash
export PYTHONUTF8=1
export PYTHONIOENCODING=utf-8
export XIAOVOX_LOCALE="\${XIAOVOX_LOCALE:-en_US}"
export XIAOVOX_LANG="\${XIAOVOX_LANG:-en_US}"
cd "${REPO_ROOT}"
exec "${REPO_ROOT}/.venv/bin/python" "${REPO_ROOT}/main.py" "\$@"
EOF
chmod +x "${SHIM_PATH}"

for RC_FILE in "${HOME}/.bashrc" "${HOME}/.zshrc"; do
    if [ -f "${RC_FILE}" ] && ! grep -q 'HOME/.local/bin' "${RC_FILE}" 2>/dev/null; then
        printf '\n# Added by XiaoVox installer\nexport PATH="$HOME/.local/bin:$PATH"\n' >> "${RC_FILE}"
    fi
done
export PATH="${HOME}/.local/bin:${PATH}"

# 4. Default English locale configuration
echo "[4/6] Configuring default English locale (en_US)..."
export XIAOVOX_LOCALE="en_US"
export XIAOVOX_LANG="en_US"
export PYTHONUTF8=1
export PYTHONIOENCODING="utf-8"

# 5. OS-specific Browser Agent setup
EGO_DOWNLOAD_URL="https://lite.ego.app/download"
if [ "${OS_NAME}" = "Darwin" ]; then
    echo "[5/6] macOS detected: Checking Ego Lite (ego-browser) browser agent..."
    if command -v ego-browser >/dev/null 2>&1 || [ -f "${HOME}/.local/share/ego/active_version_dir/ego-browser" ] || [ -f "/Applications/Ego.app/Contents/MacOS/ego-browser" ]; then
        echo "      Ego Lite detected — full browser automation ready."
    else
        echo "      [!] XiaoVox Recommendation: Ego Lite (ego-browser) is not installed yet."
        echo "          Install Ego Lite first and complete its GUI onboarding so XiaoVox can control your browser."
        echo "          Official download: ${EGO_DOWNLOAD_URL}"
        if [ -t 0 ] && [ -z "${CI:-}" ]; then
            read -r -p "      Open ${EGO_DOWNLOAD_URL} in your default browser now? [Y/n] " REPLY
            if [ -z "${REPLY}" ] || [[ "${REPLY}" =~ ^[Yy]$ ]]; then
                open "${EGO_DOWNLOAD_URL}" >/dev/null 2>&1 || true
                echo "      Opened Ego Lite download page. Finish the installer & GUI onboarding, then run 'xiaovox start'."
            fi
        fi
    fi
elif [ "${OS_NAME}" = "Linux" ]; then
    echo "[5/6] Linux detected: Configuring existing-browser Chrome DevTools Protocol (CDP) bridge..."
    FOUND_BROWSER=""
    for B in google-chrome google-chrome-stable chromium chromium-browser brave-browser microsoft-edge; do
        if command -v "${B}" >/dev/null 2>&1; then
            FOUND_BROWSER="${B}"
            break
        fi
    done
    if [ -n "${FOUND_BROWSER}" ]; then
        echo "      Browser detected: ${FOUND_BROWSER}"
        echo "      No Ego Lite needed on Linux! XiaoVox connects to your existing browser session via CDP (port 9222)."
        echo "      Tip: To share your already-logged-in session, start Chrome with:"
        echo "           ${FOUND_BROWSER} --remote-debugging-port=9222"
    else
        echo "      No Chromium-based browser found yet. Install Chrome or Chromium to enable Linux CDP browser control."
    fi
else
    echo "[5/6] Unrecognized OS (${OS_NAME}): Skipping browser agent setup."
fi

# 6. Run XiaoVox Doctor & MCP Tool Verification
echo "[6/6] Running XiaoVox Doctor & verifying all MCP tools..."
"${REPO_ROOT}/.venv/bin/python" "${REPO_ROOT}/main.py" doctor

echo ""
echo "=========================================================="
echo "  XiaoVox installation complete!"
echo "=========================================================="
echo "Open any terminal (even after restarting) and run:"
echo "  xiaovox start    - Launch the XiaoVox Desktop UI"
echo "  xiaovox update   - Pull latest release & sync packages"
echo "  xiaovox doctor   - Check system, browser agent & 67 MCP tools"
echo "  xiaovox version  - Show installed version"
