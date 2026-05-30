"""
MCP Streamable HTTP server — exposes Daedalus to any MCP-capable IDE tool
(Cline, Continue, Kilo Code, Claude Code).

Protocol: JSON-RPC 2.0 over HTTP.
GET /mcp   → tool discovery (capabilities)
POST /mcp  → tool invocations
"""
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from app.storage import postgres as db
from app.runner.orchestrator import orchestrator

router = APIRouter()

_TOOLS = [
    {
        "name": "submit_task",
        "description": "Submit a coding task to Daedalus. Returns a job_id to track progress.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "description": {"type": "string", "description": "What to build or fix"},
                "repo": {"type": "string", "description": "GitHub repository URL"},
                "branch": {"type": "string", "description": "Target branch (default: main)"},
            },
            "required": ["description", "repo"],
        },
    },
    {
        "name": "get_task_status",
        "description": "Get current status and cost of a Daedalus job.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "cancel_task",
        "description": "Cancel a pending or running Daedalus job.",
        "inputSchema": {
            "type": "object",
            "properties": {"task_id": {"type": "string"}},
            "required": ["task_id"],
        },
    },
    {
        "name": "list_jobs",
        "description": "List all recent Daedalus jobs with their status.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

@router.get("")
async def mcp_discovery():
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "daedalus", "version": "1.0.0"},
        "tools": _TOOLS,
    }

@router.post("")
async def mcp_invoke(request: Request):
    body = await request.json()
    method = body.get("method", "")
    params = body.get("params", {})
    req_id = body.get("id")

    if method == "tools/list":
        return _jsonrpc(req_id, {"tools": _TOOLS})

    if method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})
        result = await _dispatch(tool_name, args)
        return _jsonrpc(req_id, {"content": [{"type": "text", "text": str(result)}]})

    return _jsonrpc(req_id, None, error={"code": -32601, "message": f"Unknown method: {method}"})

async def _dispatch(tool: str, args: dict):
    if tool == "submit_task":
        job = await db.create_job(args["repo"], args["description"], args.get("branch", "main"))
        await orchestrator.enqueue(job.id)
        return {"job_id": job.id, "status": job.status}

    if tool == "get_task_status":
        job = await db.get_job(args["task_id"])
        if not job:
            return {"error": "not_found"}
        return job.to_dict()

    if tool == "cancel_task":
        await db.update_job_status(args["task_id"], "failed", error_msg="Cancelled via MCP")
        return {"cancelled": True}

    if tool == "list_jobs":
        jobs = await db.list_jobs()
        return [j.to_dict() for j in jobs]

    return {"error": f"unknown tool: {tool}"}

def _jsonrpc(req_id, result, error=None):
    resp = {"jsonrpc": "2.0", "id": req_id}
    if error:
        resp["error"] = error
    else:
        resp["result"] = result
    return JSONResponse(resp)
