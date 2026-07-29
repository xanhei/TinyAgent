import os
import difflib
import shutil
import json

# --- root directory setup ---
MAIN_ROOT_DIR = os.path.abspath(os.getcwd())
SESSION_DIR_NAME = ".tinyagent" # The single, consistent session directory name
SESSION_DIR = os.path.join(MAIN_ROOT_DIR, SESSION_DIR_NAME)

# Manifest file to track changes for revert purposes
MANIFEST_FILE_NAME = "_tinyagent_manifest.json"
MANIFEST_PATH = os.path.join(SESSION_DIR, MANIFEST_FILE_NAME)

# The session backup directory and manifest will be managed by chat.py's run_chat_loop
# No automatic creation here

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

def delete_session_files():
    """Deletes the .tinyagent directory and all its contents IF it's a valid path."""
    # Ensure it's a sub-directory of MAIN_ROOT_DIR for safety
    if os.path.isabs(SESSION_DIR) and SESSION_DIR.startswith(MAIN_ROOT_DIR) and os.path.exists(SESSION_DIR):
        print(f"Clearing contents of .tinyagent directory: {SESSION_DIR}")
        for item in os.listdir(SESSION_DIR):
            item_path = os.path.join(SESSION_DIR, item)
            if os.path.isfile(item_path):
                os.remove(item_path)
            elif os.path.isdir(item_path):
                shutil.rmtree(item_path)
    else:
        print(f"Skipping .tinyagent directory cleanup: Path '{SESSION_DIR}' is not valid or safe.")

def _read_manifest():
    """Reads the manifest file for the current session."""
    if os.path.exists(MANIFEST_PATH):
        try:
            with open(MANIFEST_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except json.JSONDecodeError:
            print(f"Warning: Manifest file '{MANIFEST_PATH}' is corrupted or empty. Starting fresh.")
            return {}
    return {}

def _write_manifest(manifest):
    """Writes the manifest file for the current session."""
    os.makedirs(SESSION_DIR, exist_ok=True) # Ensure SESSION_DIR exists before writing manifest
    with open(MANIFEST_PATH, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, indent=4)

def revert_project_state():
    """
    Reverts all changes made during the session based on the manifest.
    Restores original files and deletes newly created ones.
    """
    manifest = _read_manifest()
    reverted_files = []
    deleted_files = []
    errors = []

    # Phase 1: Restore backed-up original content
    for relative_path, status in manifest.items():
        if status == "EXISTS":
            backup_full_path = os.path.join(SESSION_DIR, relative_path)
            main_root_full_path = safe_path(relative_path) # Use safe_path for destination

            if os.path.exists(backup_full_path):
                try:
                    os.makedirs(os.path.dirname(main_root_full_path), exist_ok=True)
                    shutil.copy2(backup_full_path, main_root_full_path)
                    reverted_files.append(relative_path)
                except Exception as e:
                    errors.append(f"Failed to restore '{relative_path}': {str(e)}")
            else:
                errors.append(f"Backup for '{relative_path}' not found in '{SESSION_DIR}'.")
        # --- If handling 'DELETED' status later, it would go here ---

    # Phase 2: Delete newly created files
    for relative_path, status in manifest.items():
        if status == "NEWLY_CREATED":
            main_root_full_path = safe_path(relative_path) # Use safe_path for target

            if os.path.exists(main_root_full_path):
                try:
                    os.remove(main_root_full_path)
                    deleted_files.append(relative_path)
                except Exception as e:
                    errors.append(f"Failed to delete newly created file '{relative_path}': {str(e)}")
            else:
                # File already doesn't exist, which is fine
                pass
    }

def propose_task_completion():
    """
    Called by the agent to indicate it believes the current task is complete.
    This informs the user that the agent thinks the task is done and awaits confirmation.
    """
    return {"status": "success", "message": "Agent believes the task is complete and awaits user confirmation."}
    
def confirm_task_completion():
    return {"status": "success", "message": "Agent agrees with the user that the task is complete"}

def generate_summary(client, model, messages, assistant):
    """
    Generates a concise summary of the completed task based on the task-confined message history.
    This summary is then appended to the main chat history to provide context for future tasks.
    """
    summary_prompt = (
        "Based on the following task-specific conversation history, "
        "please provide a concise summary of what was accomplished, what changes were made, "
        "and any key decisions or outcomes. This summary will be used to brief "
        "the AI on past tasks. Focus on high-level achievements and impacts, "
        "not conversational turns. Keep it under 200 words."
    )

    # Prepend the summary prompt to the task messages
    summary_messages = [{"role": "system", "content": summary_prompt}] + messages

    try:
        stream = client.chat.completions.create(
            model=model,
            messages=summary_messages,
            stream=True,
        )

        summary_content = ""
        print(f"\n{assistant}: Generating task summary...", end='', flush=True) # Indicate summary generation
        for chunk in stream:
            if chunk.choices[0].delta.content is not None:
                summary_content += chunk.choices[0].delta.content
                print(chunk.choices[0].delta.content, end='', flush=True) # Stream summary
        print("\n", end='', flush=True) # Newline after summary

        return {"role": "system", "content": f"Task Summary: {summary_content}"}
    except Exception as e:
        print(f"\nError generating summary: {e}")
        return {"role": "system", "content": "Task Summary: Failed to generate summary due to an error."}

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

def read_file(path: str):
    """
    Read the contents of a file relative to the current project root.
    Excludes reading the manifest file.
    """
    # Ensure path doesn't reference the manifest within .tinyagent or the .tinyagent dir itself
    if path == MANIFEST_FILE_NAME or path.startswith(SESSION_DIR_NAME + os.sep):
        return {"error": f"Access to manifest file or '{SESSION_DIR_NAME}' directory is restricted: {path}"}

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


def write_file(path: str, content: str):
    """
    Write content to a file relative to the current project root.
    Before writing, if this is the first modification to 'path' in this session,
    its original content is backed up to SESSION_DIR and an entry is made in the manifest.
    """
    # Ensure path doesn't reference the manifest within .tinyagent or the .tinyagent dir itself
    if path == MANIFEST_FILE_NAME or path.startswith(SESSION_DIR_NAME + os.sep):
        return {"error": f"Writing to manifest file or '{SESSION_DIR_NAME}' directory is restricted: {path}"}

    full_path_in_main = safe_path(path)
    manifest = _read_manifest()

    # --- Lazy Backup Logic ---
    if path not in manifest:
        # This file is being touched for the first time by write_file in this session
        backup_path_in_session = os.path.join(SESSION_DIR, path)

        if os.path.exists(full_path_in_main):
            # File exists in MAIN_ROOT_DIR, so back up its current content
            try:
                os.makedirs(os.path.dirname(backup_path_in_session), exist_ok=True)
                with open(full_path_in_main, 'r', encoding='utf-8') as f_main:
                    original_content = f_main.read()
                with open(backup_path_in_session, 'w', encoding='utf-8') as f_backup:
                    f_backup.write(original_content)
                manifest[path] = "EXISTS" # Mark as having existed and backed up
                _write_manifest(manifest)
                print(f"Backed up original content of '{path}' to '{backup_path_in_session}'.")
            except Exception as e:
                return {"error": f"Failed to backup original file '{path}': {str(e)}"}
        else:
            # File does not exist in MAIN_ROOT_DIR, so it's a new file creation
            manifest[path] = "NEWLY_CREATED" # Mark as newly created
            _write_manifest(manifest)
            print(f"Tracking new file creation for '{path}'.")
    # --- End Lazy Backup Logic ---

    try:
        os.makedirs(os.path.dirname(full_path_in_main), exist_ok=True)
        with open(full_path_in_main, "w", encoding="utf-8") as f:
            f.write(content)
        return {"path": path, "status": "success"}
    except Exception as e:
        return {"error": f"Failed to write file {path}: {str(e)}"}

# dummy function, real handling occurs in run_tool_loop()
def request_help():
    pass
    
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
