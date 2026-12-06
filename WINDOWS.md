# Windows setup with Docker Desktop

Use this guide for one personal Microsoft account. Docker runs the server in Linux with no published ports. The OpenAI tunnel client runs on Windows.

## 1. Prepare the checkout

1. Install [Git for Windows](https://git-scm.com/install/windows), [PowerShell 7](https://learn.microsoft.com/en-us/powershell/scripting/install/install-powershell-on-windows), and [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/).
2. Clone this private repository into a local project directory using the URL from GitHub's **Code** button. Open a **PowerShell 7** terminal in the checkout.
3. Start Docker Desktop and ensure it uses Linux containers. Check the Docker engine and Compose, then build the image and run the offline tests:

```powershell
docker info --format '{{.OSType}}'
docker compose version
.\Manage-ToDo.ps1 -Action Build
.\Manage-ToDo.ps1 -Action Test
```

The first command should print `linux`. The test command runs without a live Microsoft sign-in.

## 2. Sign in to Microsoft To Do

Complete the [Microsoft Entra registration](README.md#1-register-microsoft-access). Replace `YOUR_APPLICATION_CLIENT_ID` with the **Application (client) ID** from Entra:

```powershell
.\Manage-ToDo.ps1 -Action Login -ClientId YOUR_APPLICATION_CLIENT_ID
```

Open the Microsoft address printed in the terminal. For personal accounts, this is typically [microsoft.com/link](https://www.microsoft.com/link). Enter the device code, sign in with the personal account you want to connect, and review the consent prompt. Then run:

```powershell
.\Manage-ToDo.ps1 -Action Check
```

The check prints how many lists Microsoft Graph returned on the first page. Docker keeps the Microsoft session in the private `microsoft-todo-mcp_todo-auth` volume.

## 3. Prepare the tunnel client

1. Create the tunnel and its restricted secret key by following [steps 1 and 2 in the private tunnel setup](README.md#3-create-a-private-openai-tunnel).
2. Download the full Windows ZIP from the [official tunnel-client release](https://github.com/openai/tunnel-client/releases/latest). Choose the `tunnel-client-<version>-windows-amd64.zip` or `tunnel-client-<version>-windows-arm64.zip` archive for your machine. Use the full client because the launchers use managed runtimes.
3. Compare the archive's SHA-256 digest with the digest shown for that asset in the official GitHub release. Compute the local digest with `Get-FileHash -Algorithm SHA256 -LiteralPath .\path\to\archive.zip`. Extract the archive's contents into `tools\tunnel-client` under the checkout. Verify that `tools\tunnel-client\tunnel-client.exe` exists.

## 4. Start the tunnel on Windows

Replace `YOUR_TUNNEL_ID` with the tunnel ID from Platform. At the hidden prompt, paste the separate secret key beginning with `sk-` and press Enter.

```powershell
.\Configure-Tunnel.ps1 -TunnelId YOUR_TUNNEL_ID
.\Manage-Tunnel.ps1 -Action Start
.\Manage-Tunnel.ps1 -Action Status
```

The launcher encrypts the secret for your Windows account with DPAPI and stores it under `.runtime`. The tunnel status should report that the process is running, healthy, and ready. If startup or discovery fails, run:

```powershell
.\Manage-Tunnel.ps1 -Action Doctor
```

## 5. Connect and verify in ChatGPT

Follow [Connect in ChatGPT and verify](README.md#4-connect-in-chatgpt-and-verify). Keep Docker Desktop and the tunnel process running while you use the plugin.

## Operation and sign-out

After a reboot, start Docker Desktop, then run `.\Manage-Tunnel.ps1 -Action Start` under the same Windows account. To stop the tunnel or remove the local Microsoft session, run:

```powershell
.\Manage-Tunnel.ps1 -Action Stop
docker compose run --rm --no-deps -T todo logout
```

The tunnel tools and local runtime files, including the encrypted OpenAI key, are excluded from Git. The Docker volume stays on the machine.
