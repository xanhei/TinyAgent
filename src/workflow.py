import os
import difflib
import uuid
import shutil

# --- root directory setup ---
MAIN_ROOT_DIR = os.path.abspath(os.getcwd())
SESSION_ID = str(uuid.uuid4()) # Unique ID for the current session
SESSION_DIR_NAME = os.path.join(".codex", SESSION_ID) # Relative path for display
SESSION_DIR = os.path.join(MAIN_ROOT_DIR, SESSION_DIR_NAME)

# Create the session backup directory if it doesn't exist
os.makedirs(SESSION_DIR, exist_ok=True)

def generate_diff(old_content, new_content, file_path=""):
    """
    Generates a unified diff between old and new content,
    adjusting file_path for display relative to the main project root.
    """
    old_lines = old_content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)
    return "".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{file_path}", tofile=f"b/{file_path}"))

def safe_path(rel_path, base_dir=MAIN_ROOT_DIR):
    """
    Resolve a path relative to a base_dir and ensure it doesn't escape the MAIN_ROOT_DIR.
    """
    full_path = os.path.abspath(os.path.join(base_dir, rel_path))
    if not full_path.startswith(MAIN_ROOT_DIR):
        raise ValueError(f"Path '{rel_path}' escapes the main project root: {full_path}")
    return full_path

def delete_session_dir():
    """Deletes the temporary session directory and all its contents."""
    if os.path.exists(SESSION_DIR) and SESSION_DIR.startswith(os.path.join(MAIN_ROOT_DIR, ".codex")):
        print(f"Deleting session backup directory: {SESSION_DIR}")
        shutil.rmtree(SESSION_DIR)
    else:
        print("Skipping session backup directory deletion: Path is not valid or safe.")

def revert_all_changes():
    """
    Reverts all changes made during the session by copying original files from SESSION_DIR
    back to MAIN_ROOT_DIR.
    """
    reverted_files = []
    errors = []

    for root, _, files in os.walk(SESSION_DIR):
        for file in files:
            backup_full_path = os.path.join(root, file)
            # Construct the relative path from SESSION_DIR
            relative_path = os.path.relpath(backup_full_path, SESSION_DIR)
            main_root_full_path = os.path.join(MAIN_ROOT_DIR, relative_path)

            try:
                # Ensure the target directory exists in MAIN_ROOT_DIR
                os.makedirs(os.path.dirname(main_root_full_path), exist_ok=True)
                shutil.copy2(backup_full_path, main_root_full_path)
                reverted_files.append(relative_path)
            except Exception as e:
                errors.append(f"Failed to revert {relative_path}: {str(e)}")
    
    # After reverting, delete any new files created in MAIN_ROOT_DIR that weren't in initial backup
    # This is a bit more complex and might need separate tracking of created files.
    # For now, this just reverts existing files.

    if errors:
        return {"status": "error", "message": "Some files failed to revert.", "details": errors, "reverted_files": reverted_files}
    
    return {"status": "success", "message": "All changes reverted successfully to session start.", "reverted_files": reverted_files}

def propose_task_completion():
    """
    Called by the agent to indicate it believes the current task is complete.
    This informs the user that the agent thinks the task is done and awaits confirmation.
    """
    return {"status": "success", "message": "Agent believes the task is complete and awaits user confirmation."}

# --- new tool implementations moved from tools.py ---
def list_directory(path="."):
    """List files and folders in a directory relative to the current project root."""
    full_path = safe_path(path)
    
    if not os.path.isdir(full_path):
        return {"error": f"Not a directory: {path}"}

    entries = []
    for entry in sorted(os.listdir(full_path)):
        if entry.startswith(".") or entry in ("node_modules", "__pycache__", "venv", ".codex"): # Exclude .codex
            continue
        entry_path = os.path.join(full_path, entry)
        entries.append(entry + ("/" if os.path.isdir(entry_path) else ""))
    return {"path": path, "entries": entries}

def read_file(path):
    """Read the contents of a file relative to the current project root."""
    full_path = safe_path(path)

    if not os.path.isfile(full_path):
        return {"error": f"Not a file: {path}"}
    try:
        with open(full_path, "r", encoding="utf-8") as f:
            content = f.read()
        return {"path": path, "content": content}
    except UnicodeDecodeError:
        return {"error": f"Cannot read binary file: {path}"}
    except Exception as e:
        return {"error": f"Failed to read file {path}: {str(e)}"}

def write_file(path, content):
    """Write content to a file relative to the current project root."""
    full_path = safe_path(path)
    try:
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        with open(full_path, "w", encoding="utf-8") as f:
            f.write(content)
        return {"path": path, "status": "success"}
    except Exception as e:
        return {"error": f"Failed to write file {path}: {str(e)}"}

def run_command(command: str):
    """
    Executes a shell command and captures its stdout and stderr.
    This tool should be used carefully as it allows execution of arbitrary commands.
    """
    import subprocess
    try:
        # Using subprocess.run for better control and capturing output
        result = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True, # Decode stdout/stderr as text
            cwd=MAIN_ROOT_DIR, # Run commands from the project root
            check=True # Raise an exception for non-zero exit codes
        )
        return {
            "success": True,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    except subprocess.CalledProcessError as e:
        return {
            "success": False,
            "stdout": e.stdout,
            "stderr": e.stderr,
            "error": f"Command failed with exit code {e.returncode}"
        }
    except Exception as e:
        return {
            "success": False,
            "stdout": "",
            "stderr": str(e),
            "error": f"Failed to execute command: {str(e)}"
        }


def linter(file_path: str):
    """
    Runs flake8 on a given file path and returns its output.
    Returns a dictionary indicating success or failure, and the linting output.
    """
    # run_command is now in the same file, so a direct call works.
    try:
        # Ensure flake8 is installed and accessible via PATH
        # The command to run flake8 only on the specified file
        command = f"flake8 --isolated --force-style=full --exit-zero {safe_path(file_path)}"
        result = run_command(command)

        if result["success"]:
            # flake8 --exit-zero means it will always exit with 0,
            # so we check stdout for actual errors.
            if result["stdout"].strip():
                return {
                    "success": False,
                    "message": "Linting found errors.",
                    "output": result["stdout"],
                    "file_path": file_path
                }
            else:
                return {
                    "success": True,
                    "message": "Linting passed with no errors.",
                    "output": "",
                    "file_path": file_path
                }
        else:
            return {
                "success": False,
                "message": f"Linting command failed: {result['error']}",
                "output": result["stderr"],
                "file_path": file_path
            }
    except Exception as e:
        return {
            "success": False,
            "message": f"An unexpected error occurred during linting: {str(e)}",
            "output": "",
            "file_path": file_path
        }
