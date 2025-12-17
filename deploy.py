import os
import configparser
import sys
import json
from typing import Any, Dict, List, Optional
from google.api_core import exceptions

import vertexai
from absl import app, flags
from dotenv import load_dotenv
from vertexai import agent_engines
from vertexai.preview import reasoning_engines
from data_quality_agent.agent import root_agent


# Get the path to data_quality_agent/config.ini (relative to deploy.py location)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))  # folder where deploy.py is
CONFIG_PATH = os.path.join(BASE_DIR, "data_quality_agent", "config.ini")

# Read the config file
config = configparser.ConfigParser()
config.read(CONFIG_PATH)

# Accessing secret_id from config file.
secret_id = config.get("BIGQUERY", "SECRET_ID")

FLAGS = flags.FLAGS
flags.DEFINE_string("project_id", None, "GCP project ID.")
flags.DEFINE_string("location", None, "GCP location.")
flags.DEFINE_string("bucket", None, "GCP bucket.")
flags.DEFINE_string("resource_id", None, "ReasoningEngine resource ID.")
flags.DEFINE_string("user_id", "test_user", "User ID for session operations.")
flags.DEFINE_string("session_id", None, "Session ID for operations.")
flags.DEFINE_bool("create", False, "Creates a new deployment.")
flags.DEFINE_bool("delete", False, "Deletes an existing deployment.")
flags.DEFINE_bool("list", False, "Lists all deployments.")
flags.DEFINE_bool("create_session", False, "Creates a new session.")
flags.DEFINE_bool("list_sessions", False, "Lists all sessions for a user.")
flags.DEFINE_bool("get_session", False, "Gets a specific session.")
flags.DEFINE_bool("send", False, "Sends a message to the deployed agent.")
flags.DEFINE_string(
    "message",
    "Shorten this message: Hello, how are you doing today?",
    "Message to send to the agent.",
)
flags.mark_bool_flags_as_mutual_exclusive(
    [
        "create",
        "delete",
        "list",
        "create_session",
        "list_sessions",
        "get_session",
        "send",
    ]
)

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "data_quality_agent/.env"))

# BQ_PROJECT_ID ="tjscszs-agbg-sdf-ai"
BQ_PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT")
print("BQ_PROJECT_IDBQ_PROJECT_IDBQ_PROJECT_IDBQ_PROJECT_ID",BQ_PROJECT_ID)

from google.oauth2 import service_account
from google.cloud import secretmanager


def get_secret(secret_id: str, project_id: str) -> str:
    client = secretmanager.SecretManagerServiceClient()
    name = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
    response = client.access_secret_version(name=name)
    value = response.payload.data.decode("UTF-8")
    print(f"Retrieved secret {secret_id}: {repr(value)}")
    return value

# # secret_value = access_secret_version("sdf-api-key", BQ_PROJECT_ID)
# # service_account_info = json.loads(secret_value)

# google_api_key = get_secret("sdf-api-key", BQ_PROJECT_ID)
google_api_key = get_secret(secret_id, BQ_PROJECT_ID)


def create() -> None:
    """Creates a new deployment."""
    # First wrap the agent in AdkApp
    app = reasoning_engines.AdkApp(
        agent=root_agent,
        enable_tracing=True,
    )

    # Now deploy to Agent Engine
    remote_app = agent_engines.create(
        agent_engine=app,
        display_name="SDF-Data Quality Agent",
        description="An assistant that analyzes data quality of file (CSV, JSON, Parquet) in a Google Cloud Storage bucket.",
        requirements= 'data_quality_agent/requirements.txt',
        extra_packages=["./data_quality_agent"],
        env_vars={
            # "GOOGLE_API_KEY": os.getenv("GOOGLE_API_KEY"),
            "GOOGLE_API_KEY": google_api_key,
            "GOOGLE_GENAI_USE_VERTEXAI": os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE"),
            # "GOOGLE_GENAI_USE_VERTEXAI": os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE"),

        },
        # env_vars=["GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI"],
    )
    print(f"Created remote app: {remote_app.resource_name}")


# def create() -> None:
#     """Creates a new deployment."""
#     # Now deploy to Agent Engine
#     remote_app = agent_engines.create(
#         agent_engine=root_agent,
#         display_name="Data Quality Agent V3",
#         description="An assistant that analyzes data quality of file (CSV, JSON, Parquet) in a Google Cloud Storage bucket, provides  detailed report, primary key updation, download and deleting report and deletion of file.",
#         requirements= 'data_quality_agent/requirements.txt',
#         extra_packages=["./data_quality_agent"],
#         env_vars={
#             # "GOOGLE_API_KEY": os.getenv("GOOGLE_API_KEY"),
#             "GOOGLE_API_KEY": google_api_key,
#             "GOOGLE_GENAI_USE_VERTEXAI": os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE"),
#             # "GOOGLE_GENAI_USE_VERTEXAI": os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "FALSE"),

#         },
#         # env_vars=["GOOGLE_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI"],
#     )
#     print(f"Created remote app: {remote_app.resource_name}")


def delete(resource_id: str) -> None:
    """Deletes an existing deployment."""
    remote_app = agent_engines.get(resource_id)
    remote_app.delete(force=True)
    print(f"Deleted remote app: {resource_id}")


def list_deployments() -> None:
    """Lists all deployments."""
    deployments = agent_engines.list()
    if not deployments:
        print("No deployments found.")
        return
    print("Deployments:")
    for deployment in deployments:
        print(f"- {deployment.resource_name}")


def create_session(resource_id: str, user_id: str) -> None:
    """Creates a new session for the specified user."""
    try:
        remote_app = agent_engines.get(resource_id)
        remote_session = remote_app.create_session(user_id=user_id)
        print("Raw session response:", json.dumps(remote_session, indent=2))
        print("Created session:")
        print(f"  Session ID: {remote_session.get('id', 'N/A')}")
        print(f"  User ID: {remote_session.get('user_id', 'N/A')}")
        print(f"  App name: {remote_session.get('app_name', 'N/A')}")
        print(f"  Last update time: {remote_session.get('last_update_time', 'N/A')}")
        print("\nUse this session ID with --session_id when sending messages.")
    except Exception as e:
        print(f"Failed to create session: {str(e)}")
        raise


def list_sessions(resource_id: str, user_id: str) -> None:
    """Lists all sessions for the specified user."""
    remote_app = agent_engines.get(resource_id)
    sessions = remote_app.list_sessions(user_id=user_id)
    print(f"Sessions for user '{user_id}':")
    for session in sessions:
        print(f"- Session ID: {session['id']}")


def get_session(resource_id: str, user_id: str, session_id: str) -> None:
    """Gets a specific session."""
    try:
        remote_app = agent_engines.get(resource_id)
        session = remote_app.get_session(user_id=user_id, session_id=session_id)
        print("Raw session response:", json.dumps(session, indent=2))
        print("Session details:")
        print(f"  ID: {session.get('id', 'N/A')}")
        print(f"  User ID: {session.get('user_id', 'N/A')}")
        print(f"  App name: {session.get('app_name', 'N/A')}")
        print(f"  Last update time: {session.get('last_update_time', 'N/A')}")
    except Exception as e:
        print(f"Failed to get session: {str(e)}")
        raise



def send_message(resource_id: str, user_id: str, session_id: str, message: str) -> List[Any]:
    """Sends a message to a specific session.

    Args:
        resource_id: The ID of the resource/deployment
        user_id: The ID of the user
        session_id: The ID of the session
        message: The message to send

    Returns:
        The response events or empty list if an error occurs

    Note:
        If the agent doesn't respond to the message, no events will be printed.
        This is normal behavior if the agent is not configured to respond to messages.
    """
    try:
        deployment = agent_engines.get(resource_id)
        print(f"Sending message: '{message}'")
        events = []
        for event in deployment.stream_query(
            user_id=user_id,
            session_id=session_id,
            message=message,
        ):
            print(f"Response event: {event}")
            events.append(event)

        if not events:
            print("No response events received from the agent.")

        return events
    except exceptions.GoogleAPIError as e:
        print(f"Error sending message to session {session_id}: {e}")
        return []

def main(argv=None):
    """Main function that can be called directly or through app.run()."""
    # Parse flags first
    if argv is None:
        argv = flags.FLAGS(sys.argv)
    else:
        argv = flags.FLAGS(argv)

    # load_dotenv()
        # Load .env file from multi_tool_agent/
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "data_quality_agent/.env"))

    # Now we can safely access the flags
    project_id = (
        FLAGS.project_id if FLAGS.project_id else os.getenv("GOOGLE_CLOUD_PROJECT")
    )
    location = FLAGS.location if FLAGS.location else os.getenv("GOOGLE_CLOUD_LOCATION")
    bucket = FLAGS.bucket if FLAGS.bucket else os.getenv("GOOGLE_CLOUD_STAGING_BUCKET")
    user_id = FLAGS.user_id

    if not project_id:
        print("Missing required environment variable: GOOGLE_CLOUD_PROJECT")
        return
    elif not location:
        print("Missing required environment variable: GOOGLE_CLOUD_LOCATION")
        return
    elif not bucket:
        print("Missing required environment variable: GOOGLE_CLOUD_STAGING_BUCKET")
        return

    vertexai.init(
        project=project_id,
        location=location,
        staging_bucket=bucket,
    )

    if FLAGS.create:
        create()
    elif FLAGS.delete:
        if not FLAGS.resource_id:
            print("resource_id is required for delete")
            return
        delete(FLAGS.resource_id)
    elif FLAGS.list:
        list_deployments()
    elif FLAGS.create_session:
        if not FLAGS.resource_id:
            print("resource_id is required for create_session")
            return
        create_session(FLAGS.resource_id, user_id)
    elif FLAGS.list_sessions:
        if not FLAGS.resource_id:
            print("resource_id is required for list_sessions")
            return
        list_sessions(FLAGS.resource_id, user_id)
    elif FLAGS.get_session:
        if not FLAGS.resource_id:
            print("resource_id is required for get_session")
            return
        if not FLAGS.session_id:
            print("session_id is required for get_session")
            return
        get_session(FLAGS.resource_id, user_id, FLAGS.session_id)
    elif FLAGS.send:
        if not FLAGS.resource_id:
            print("resource_id is required for send")
            return
        if not FLAGS.session_id:
            print("session_id is required for send")
            return
        send_message(FLAGS.resource_id, user_id, FLAGS.session_id, FLAGS.message)
    else:
        print(
            "Please specify one of: --create, --delete, --list, --create_session, --list_sessions, --get_session, or --send"
        )


if __name__ == "__main__":
    app.run(main)


