import click

from shared_codebase import (
    get_context,
    list_files,
    start_session,
    get_active_session,
    register_context,
    pause_session,
    resume_session,
    end_session,
    get_registered_agents,
    get_related_info,
    get_session_context_count
)


@click.group(invoke_without_command=True)
@click.pass_context
def sctx(ctx):
    """Shared Context CLI"""
    if ctx.invoked_subcommand is None:
        from tui.app import run
        run()


@sctx.group()
def session():
    """Session operations"""
    pass


@session.command("start")
@click.argument("args", nargs=-1)
def session_start(args):
    """Start a session. Usage: sctx session start [AGENT_NAME] GOAL"""
    if len(args) == 1:
        import getpass
        agent_name = getpass.getuser()
        goal = args[0]
    elif len(args) == 2:
        agent_name = args[0]
        goal = args[1]
    else:
        click.echo("Error: Invalid arguments. Usage: sctx session start [AGENT_NAME] GOAL", err=True)
        return

    try:
        s = start_session(agent_name, goal)
        click.echo(f"Starting session for {s.agent_name}")
        click.echo(f"Session ID: {s.session_id}")
        click.echo(f"Goal: {s.goal}")
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)


@session.command("current")
def session_current():
    """Show the current active session"""
    s = get_active_session()
    if not s:
        click.echo("No active session.")
    else:
        count = get_session_context_count(s.session_id)
        click.echo(f"Session: {s.session_id}\n")
        click.echo("Agent:")
        click.echo(f"{s.agent_name}\n")
        click.echo("Goal:")
        click.echo(f"{s.goal}\n")
        click.echo("Status:")
        click.echo(f"{s.status}\n")
        click.echo("Contexts Registered:")
        click.echo(f"{count}")


@session.command("pause")
def session_pause():
    """Pause the current active session"""
    s = get_active_session()
    if not s:
        click.echo("Error: Cannot pause session. There is no active session running.", err=True)
        return
    if s.status == 'paused':
        click.echo("Error: Cannot pause session. The current session is already paused.", err=True)
        return
    if s.status == 'ended':
        click.echo("Error: Cannot pause session. The session has already ended.", err=True)
        return
    pause_session()
    click.echo(f"Paused session: {s.session_id}")


@session.command("resume")
@click.argument("session_identifier", required=False)
def session_resume(session_identifier):
    """Resume a paused session by ID or goal"""
    # Only perform global active check if session_identifier is not provided.
    # If session_identifier is provided, delegate validation to the service layer.
    if not session_identifier:
        active_s = get_active_session()
        if active_s and active_s.status == 'active':
            click.echo("Error: Cannot resume session. An active session is already running. Please pause or end it first.", err=True)
            return

    try:
        s = resume_session(session_identifier)
        click.echo(f"Resumed session: {s.session_id}")
    except ValueError as e:
        click.echo(f"Error: Cannot resume session. {e}", err=True)


@session.command("end")
def session_end():
    """End the current active session"""
    s = get_active_session()
    if not s:
        click.echo("Error: Cannot end session. No active or paused session found.", err=True)
        return
    if s.status == 'ended':
        click.echo("Error: Cannot end session. The session has already ended.", err=True)
        return
    end_session()
    click.echo(f"Ended session: {s.session_id}")


@sctx.command("get")
@click.argument("file_path")
def get_cmd(file_path):
    """Get all registered contexts for a file"""
    rows = get_context(file_path)

    if not rows:
        click.echo("No context found.")
        return

    for row in rows:
        click.echo(f"\n[{row['agent_name']}] - {row['context_type'].upper()}")
        payload = row["payload"]
        for key, val in payload.items():
            click.echo(f"  {key.replace('_', ' ').title()}: {val}")


@sctx.command("list")
def list_cmd():
    """List all registered files with context"""
    files = list_files()
    if not files:
        click.echo("No registered files found.")
        return
    for file_path in files:
        click.echo(file_path)


@sctx.command("register")
@click.argument("file_path")
@click.option("--type", "-t", type=click.Choice(["fact", "assumption", "decision"]), default="assumption", help="Type of context")
@click.option("--content", "-c", default=None, help="Content of the context")
@click.option("--confidence", "-conf", type=int, default=None, help="Confidence score (1-5)")
@click.option("--verified-by", "-v", multiple=True, help="Names of agents verifying this context")
# Legacy options
@click.option("--action", "-a", default=None, help="Legacy action description")
@click.option("--assume", "-m", multiple=True, help="Legacy assumptions")
def register_cmd(file_path, type, content, confidence, verified_by, action, assume):
    """Register a new context event for a file under the active session"""
    try:
        if assume:
            # Legacy multi-assumption registration fallback
            for assumption in assume:
                payload = {"content": assumption}
                if action:
                    payload["action"] = action
                register_context(file_path, "assumption", payload)
            click.echo(f"Successfully registered {len(assume)} legacy assumption(s) for {file_path}")
        else:
            if not content:
                raise click.UsageError("Error: Missing option '--content' / '-c'.")

            payload = {"content": content}
            if confidence is not None:
                payload["confidence"] = confidence
            if verified_by:
                payload["verified_by"] = list(verified_by)
            if action:
                payload["action"] = action

            context = register_context(file_path, type, payload)
            click.echo(f"Successfully registered context {context.context_id} ({type}) for {file_path}")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)


@sctx.command("files")
def files_cmd():
    """List all files that currently have registered context"""
    files = list_files()
    if not files:
        click.echo("No registered files found.")
        return
    for file_path in files:
        click.echo(file_path)


@sctx.command("agents")
def agents_cmd():
    """List all agents that have contributed context"""
    agents = get_registered_agents()
    if not agents:
        click.echo("No agents found.")
        return
    for agent in agents:
        click.echo(agent)


@sctx.command("related")
@click.argument("file_path")
def related_cmd(file_path):
    """Find assumptions and related files for a given file"""
    info = get_related_info(file_path)
    
    click.echo(info["file_path"])
    click.echo()
    
    click.echo("Assumes:")
    if not info["assumptions"]:
        click.echo("\\-- None")
    else:
        for idx, assumption in enumerate(info["assumptions"]):
            char = "\\-- " if idx == len(info["assumptions"]) - 1 else "|-- "
            click.echo(f"{char}{assumption}")
            
    click.echo()
    click.echo("Related Files:")
    if not info["related_files"]:
        click.echo("\\-- None")
    else:
        for idx, other_file in enumerate(info["related_files"]):
            char = "\\-- " if idx == len(info["related_files"]) - 1 else "|-- "
            click.echo(f"{char}{other_file}")