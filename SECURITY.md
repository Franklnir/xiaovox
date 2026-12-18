# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :---: |
| `2.2.x` | Yes |
| `< 2.2.0` | No (please run `xiaovox update`) |

## Security Model & Best Practices

XiaoVox is a **local voice AI desktop agent** with MCP tools capable of running shell commands, controlling desktop windows, automating browsers, and managing files on your machine. Please follow these practices:

1. **Local-Only Browser Debugging (Linux CDP)**:
   - Always bind `--remote-debugging-port=9222` to loopback (`127.0.0.1`, Chrome's default). Never expose port `9222` on `0.0.0.0` or public networks.
2. **Protect Personal Credentials & Configs**:
   - User configuration (`config.json`), activation credentials, and runtime logs (`logs/tool_calls.jsonl`, `logs/tasks/state.json`) are stored locally and excluded from Git via `.gitignore`.
   - Never commit `.env`, `config.json`, cookies, or API keys when contributing pull requests.
3. **Review Third-Party Skills & MCP Plugins**:
   - Only install trusted `CLI-Anything` harnesses or external MCP plugins.
4. **Supervise Sensitive Browser Actions**:
   - Keep an eye on browser automation tasks when signed into financial, administrative, or sensitive accounts.

## Reporting a Vulnerability

If you discover a security vulnerability in XiaoVox, please **do not** open a public GitHub issue with exploit details. Instead:

1. Use **GitHub Private Vulnerability Reporting** under the **Security** tab of [Franklnir/xiaovox](https://github.com/Franklnir/xiaovox/security/advisories/new), or
2. Open a minimal issue requesting a private contact channel without disclosing sensitive details.

We aim to acknowledge reports within **72 hours** and release a fix promptly.
