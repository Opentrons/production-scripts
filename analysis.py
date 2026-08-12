import requests

url = "https://dcdwn0rlexusx.cloudfront.net"

def upload_protocol(file_path):
    with open(file_path, "r") as file:
        files = {"files": file}
        response = requests.post(url + "/protocols/upload", files = files)
    return response.json()["job_id"]

def get_analysis(job_id):
    response = requests.get(url + f"/protocols/{job_id}/analysis")
    return response.json()

job_id = upload_protocol("agent/fill_column_a1.py")
print(get_analysis(job_id))