import shutil
import tempfile
from pathlib import Path
import git
import httpx

async def clone(repo_url: str, token: str, target_dir: str) -> git.Repo:
    auth_url = repo_url.replace("https://", f"https://x-access-token:{token}@")
    return git.Repo.clone_from(auth_url, target_dir, depth=20, single_branch=True)

def create_branch(repo: git.Repo, job_id: str) -> str:
    branch_name = f"daedalus/job-{job_id}"
    repo.git.checkout("-b", branch_name)
    return branch_name

def stage_all(repo: git.Repo) -> None:
    repo.git.add("-A")

def commit(repo: git.Repo, message: str) -> None:
    repo.git.commit("-m", message)

def push(repo: git.Repo, branch: str, token: str) -> None:
    origin = repo.remote("origin")
    with repo.config_writer() as cw:
        remote_url = origin.url
        auth_url = remote_url.replace("https://", f"https://x-access-token:{token}@")
        cw.set_value('remote "origin"', "url", auth_url)
    repo.git.push("--set-upstream", "origin", branch)

async def open_pr(owner: str, repo_name: str, branch: str, job_id: str, brief: str, token: str) -> int:
    async with httpx.AsyncClient() as client:
        r = await client.post(
            f"https://api.github.com/repos/{owner}/{repo_name}/pulls",
            json={
                "title": f"daedalus: {brief[:72]}",
                "head": branch,
                "base": "main",
                "body": f"Automated by Daedalus (job `{job_id}`).\n\nTask: {brief}",
            },
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        r.raise_for_status()
        return r.json()["number"]

async def merge_pr(owner: str, repo_name: str, pr_number: int, token: str) -> None:
    async with httpx.AsyncClient() as client:
        r = await client.put(
            f"https://api.github.com/repos/{owner}/{repo_name}/pulls/{pr_number}/merge",
            json={"merge_method": "squash"},
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
            },
        )
        r.raise_for_status()
