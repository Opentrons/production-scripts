import requests
import time
import zipfile
import asyncio
import json
from pathlib import Path

url = "https://dcdwn0rlexusx.cloudfront.net"
AGENT_DIR = Path(__file__).resolve().parent / "agent"

async def upload_protocol(file_path):
    path = Path(file_path)
    if not path.is_file():
        path = AGENT_DIR / Path(file_path).name
    with open(path, "r") as file:
        files = {"files": file}
        response = requests.post(url + "/protocols/upload", files=files)
    return response.json()["job_id"]

async def get_analysis(job_id):
    response = requests.get(url + f"/protocols/{job_id}/analysis")
    return response.json()

async def get_result(job_id):
    zip_path = AGENT_DIR / f"{job_id}.zip"
    while True:
        response = requests.get(url + f"/protocols/{job_id}/download")
        if response.status_code == 409:
            time.sleep(2)
            continue
        response.raise_for_status()
        zip_path.write_bytes(response.content)
        return str(zip_path)

async def unzip_result(zip_path):
    with zipfile.ZipFile(zip_path, "r") as zip_ref:
        zip_ref.extractall(AGENT_DIR)
    return zip_path

async def analysis(file_path):
    job_id = await upload_protocol(file_path)
    zip_path = await get_result(job_id)
    await unzip_result(zip_path)
    with open(AGENT_DIR / "job_summary.json", "r") as f:
        result = json.load(f)
    return result["opentrons_result"]

if __name__ == "__main__":
    print(asyncio.run(analysis("agent/fill_column_a1.py")))
