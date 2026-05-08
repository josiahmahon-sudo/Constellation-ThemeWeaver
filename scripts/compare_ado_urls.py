"""Quick test: compare dev.azure.com vs visualstudio.com endpoints with the same PAT."""
import asyncio
import base64
import os
import sys

import httpx
import yaml

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    cfg_path = os.path.join(os.path.dirname(__file__), "..", "config.yaml")
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)["azure_devops"]

    token = base64.b64encode(f":{cfg['pat_token']}".encode()).decode()
    headers = {"Authorization": f"Basic {token}", "Content-Type": "application/json"}
    body = {"query": f"SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = '{cfg['project']}'"}

    org = cfg["organization"]
    proj = cfg["project"].replace(" ", "%20")

    urls = [
        f"https://dev.azure.com/{org}/{proj}/_apis/wit/wiql?api-version=7.1",
        f"https://{org}.visualstudio.com/{proj}/_apis/wit/wiql?api-version=7.1",
    ]
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
        for url in urls:
            try:
                r = await client.post(url, headers=headers, json=body)
                print(f"{r.status_code}  {url}")
                if r.status_code >= 400:
                    print(f"   body: {r.text[:200]}")
            except Exception as e:
                print(f"ERR  {url}  {e}")


if __name__ == "__main__":
    asyncio.run(main())
