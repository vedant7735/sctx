import os
from pathlib import Path
from datetime import datetime
from fastapi import APIRouter, HTTPException, Query, Response
from typing import List

router = APIRouter(prefix="/artifacts", tags=["artifacts"])

def get_category_type(path_str: str) -> str:
    """Determine category type based on filename/path."""
    lower_path = path_str.lower()
    if "adr" in lower_path or "decision" in lower_path:
        return "decision"
    elif "contract" in lower_path:
        return "contract"
    elif "traceability" in lower_path:
        return "traceability"
    
    # Check for code extensions
    _, ext = os.path.splitext(lower_path)
    if ext in (".py", ".js", ".ts", ".go", ".java", ".c", ".cpp", ".rs", ".h"):
        return "code"
    
    return "other"

@router.get("")
def list_artifacts(session_id: str = Query(..., description="The session ID to list artifacts for")):
    session_dir = Path("sessions") / session_id
    if not session_dir.exists() or not session_dir.is_dir():
        # If the session folder does not exist, return an empty list
        return []
    
    results = []
    # Walk the directory recursively
    for root, dirs, files in os.walk(session_dir):
        for file in files:
            file_path = Path(root) / file
            # Get path relative to the session root directory
            try:
                rel_path = file_path.relative_to(session_dir).as_posix()
            except ValueError:
                continue
            
            # Skip hidden files/folders (e.g. starting with .)
            if any(part.startswith(".") for part in Path(rel_path).parts):
                continue
                
            stat = file_path.stat()
            size = stat.st_size
            mod_time = datetime.fromtimestamp(stat.st_mtime).isoformat()
            category = get_category_type(rel_path)
            
            results.append({
                "path": rel_path,
                "size": size,
                "category": category,
                "modified_at": mod_time
            })
            
    # Sort results by relative path for stability
    results.sort(key=lambda x: x["path"])
    return results

@router.get("/{path:path}")
def get_artifact(path: str, session_id: str = Query(..., description="The session ID to retrieve the artifact from")):
    session_dir = Path("sessions") / session_id
    if not session_dir.exists() or not session_dir.is_dir():
        raise HTTPException(status_code=404, detail=f"Session folder not found for session_id '{session_id}'")
    
    # Path traversal protection
    try:
        resolved_base = session_dir.resolve()
        target_path = (session_dir / path).resolve()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid path representation: {e}")
        
    # Check if target_path exists
    if not target_path.exists() or not target_path.is_file():
        raise HTTPException(status_code=404, detail=f"Artifact '{path}' not found")
        
    # Boundary check to prevent boundary escapes
    if resolved_base not in target_path.parents and resolved_base != target_path:
        raise HTTPException(status_code=400, detail="Path traversal attempt detected")
        
    try:
        content = target_path.read_text(encoding="utf-8")
        return Response(content=content, media_type="text/plain")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading artifact: {e}")
