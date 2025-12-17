import configparser
import os
from google.adk.agents import Agent
from data_quality_agent.tool import generate_data_quality_report3_2_1,update_primary_key,delete_file_from_gcs,delete_report_from_gcs,download_report_from_gcs,finalize_report_with_llm_feedback
from data_quality_agent.prompt import SHORTEN_PROMPT2,SHORTEN_PROMPT3
from google.adk.sessions import InMemorySessionService
from google.adk.runners import Runner

# Get the path to config.ini (same directory as this file)
config_path = os.path.join(os.path.dirname(__file__), "config.ini")

# Read the config file
config = configparser.ConfigParser()
config.read(config_path)

# Access variables
model = config["LLM_MODEL"]["MODEL"]
name = config["LLM_MODEL"]["AGENT_NAME"]
description = config["LLM_MODEL"]["AGENT_DESC"]

"""Data Quality Agent for analyzing file in GCS"""
root_agent = Agent(
    model=model,  # Replace with your preferred model
    name=name,
    description=description,
    instruction=SHORTEN_PROMPT3,
    tools=[generate_data_quality_report3_2_1,update_primary_key,delete_file_from_gcs,download_report_from_gcs,delete_report_from_gcs,finalize_report_with_llm_feedback]

) 


session_service = InMemorySessionService()
# Initialize the runner with artifact and session services
runner = Runner(
    agent=root_agent,
    app_name="data_quality_app",
    session_service=session_service,
)
