# Microsoft To Do MCP

A private MCP server for one Microsoft To Do account. ChatGPT can manage tasks through Microsoft Graph. The server runs on your machine via standard input and output. OpenAI Secure MCP Tunnel connects it to ChatGPT without opening a public server port.

| Area | Supported actions |
| --- | --- |
| Lists | List, create, rename, and delete |
| Tasks | Search by title or notes, read, create, edit, complete, reopen, and delete |
| Task details | Notes, due and start dates, reminders, importance, recurrence, status, and existing category assignments |
| Checklists and links | List, add, edit, and delete checklist steps and task links |
| Attachments | List file metadata, attach supplied base64 bytes up to 256 KiB, and delete |

The default time zone is Australia/Melbourne. Searches return incomplete tasks by default. My Day, list groups, manual ordering, moves between lists, and list sharing are outside this integration. Attachments must be supplied as bytes.

On Windows, follow the [Windows Docker setup](WINDOWS.md). On Linux or macOS, follow the steps on this page. Both start with Microsoft Entra registration.

## 1. Register Microsoft access

1. Sign in to the [Microsoft Entra admin center](https://entra.microsoft.com/) with an account that can register apps in a directory. Go to **Entra ID → App registrations → New registration**.
2. Enter **To Do MCP** as the app name. Under **Supported account types**, choose **Personal accounts only**. Leave **Redirect URI** blank and select **Register**.
3. Open the app's **Authentication** page. Under **Advanced settings**, or **Settings** in the newer view, turn on **Allow public client flows** and save.
4. Open **API permissions → Add a permission → Microsoft Graph → Delegated permissions**. Find **Tasks.ReadWrite** and add it. Remove the default **User.Read** under **Configured permissions** if it appears. This app uses delegated task access and needs no client secret.
5. Copy **Application (client) ID** from **Overview**. Use that GUID in the login command.

See the [Microsoft Entra registration guide](https://learn.microsoft.com/en-us/entra/identity-platform/quickstart-register-app) and the [Microsoft Graph permissions reference](https://learn.microsoft.com/en-us/graph/permissions-reference#tasksreadwrite).

## 2. Run on Linux or macOS

From a local project directory, clone the repository and open the checkout. With Python 3.10 or newer, run:

```bash
git clone https://github.com/CyberShubhs/microsoft-todo-mcp.git
cd microsoft-todo-mcp
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m unittest -v
.venv/bin/python server.py login --client-id YOUR_APPLICATION_CLIENT_ID --tenant consumers
```

Open the Microsoft URL printed by the login command. Personal account sign-in typically uses [microsoft.com/link](https://www.microsoft.com/link). Enter the device code and approve the requested To Do access with the personal account you want to connect. Then verify access with a read-only call:

```bash
.venv/bin/python server.py check
```

For a work or school account, choose a matching Entra account type and use its directory GUID for a single-tenant app. Access depends on the organization's device sign-in and consent policies.

## 3. Create a private OpenAI tunnel

1. Open [OpenAI Platform Tunnels](https://platform.openai.com/settings/organization/tunnels) in your personal Platform organization. Select **Create tunnel**, name it **Microsoft To Do**, and keep it scoped to your own organization and personal ChatGPT workspace. If ChatGPT later cannot find or use the tunnel, check whether your personal workspace needs to be added in the tunnel settings. Copy the tunnel ID, which starts with `tunnel_`.
2. In [Platform API keys](https://platform.openai.com/settings/organization/api-keys), select **Create new secret key**. Choose a project in that organization, then select **Restricted**. Set **Tunnels** to **Use**, which selects both tunnel permissions. Leave other permissions at **None**. The key needs **Tunnels Read** and **Use**. Save this key privately. It is separate from the tunnel ID.
3. On Linux or macOS, install the full [official tunnel-client release](https://github.com/openai/tunnel-client/releases/latest) for your host and put it on your PATH. Windows users should follow the [Windows launcher steps](WINDOWS.md#4-start-the-tunnel-on-windows) instead.

On Linux or macOS, start the client as the same operating system user who signed in to Microsoft. In Bash, enter the secret key at the hidden prompt and start the client from the checkout:

```bash
read -r -s -p "OpenAI runtime secret key: " CONTROL_PLANE_API_KEY
printf '\n'
export CONTROL_PLANE_API_KEY

tunnel-client init \
  --sample sample_mcp_stdio_local \
  --profile microsoft-todo \
  --tunnel-id YOUR_TUNNEL_ID \
  --mcp-command "\"$PWD/.venv/bin/python\" \"$PWD/server.py\" serve"

tunnel-client doctor --profile microsoft-todo --explain
tunnel-client run --profile microsoft-todo
```

The command runs in the foreground. Keep the tunnel client running while using ChatGPT.

## 4. Connect in ChatGPT and verify

1. Sign in to your personal account in [ChatGPT Plugins](https://chatgpt.com/plugins). Select **Add → Add custom MCP server** and call it **Microsoft To Do**.
2. Under **Connection**, choose **Tunnel** and enter or select the same tunnel ID.
3. Choose **No authentication** for the MCP layer **only for this private, single-user tunnel**. Microsoft authorization stays on the host and tunnel access uses your OpenAI account. Keep this custom plugin private.
4. Review the warning, check **I understand and want to continue**, then select **Create as a plugin → Connect Microsoft To Do**.
5. Open the plugin and select **Try in chat**, or mention `@Microsoft To Do` in a conversation. Ask **“Show my Microsoft To Do lists.”** A successful reply with your actual lists verifies the full connection.

If ChatGPT cannot discover the tools, verify the running tunnel, the matching tunnel ID, and [workspace and tunnel permissions](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels#permissions-and-access).

## Local use and sign-out

A local MCP client can run `.venv/bin/python /absolute/path/to/server.py serve` as the signed-in operating system user. A local client does not need an OpenAI tunnel. The Microsoft session is in the service user's private config directory.

On Linux or macOS, run `.venv/bin/python server.py logout` to remove the local Microsoft session. For Windows, see [operation and sign-out](WINDOWS.md#operation-and-sign-out). You can also revoke the app's Microsoft consent separately.

The offline tests exercise MCP tool discovery and Graph request handling with simulated Microsoft responses. Use the read-only check and a ChatGPT list request to verify live access.
