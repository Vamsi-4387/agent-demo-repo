import pandas as pd
from google.cloud import storage
import pyarrow.parquet as pq
from typing import Dict, Any, List, Optional
import os
import configparser
from google.adk.tools.tool_context import ToolContext
from google.adk.agents.callback_context import CallbackContext
from google.genai import types
import asyncio
import logging
import json
from datetime import timedelta
from google.cloud import secretmanager
from google.oauth2 import service_account

# Set up logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Get the path to config.ini (same directory as this file)
config_path = os.path.join(os.path.dirname(__file__), "config.ini")

# Read the config file
config = configparser.ConfigParser()
config.read(config_path)

# Access variables
BQ_PROJECT_ID = config["BIGQUERY"]["PROJECT_ID"]
DEFAULT_BUCKET = config["BIGQUERY"]["DEFAULT_BUCKET"]
# SERVICE_ACC_PATH = config["BIGQUERY"]["SERVICE_ACC_PATH"]
SECRET_KEY = config["BIGQUERY"]["SECRET_KEY"]

# Point to your service account key
# os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = SERVICE_ACC_PATH


def access_secret_version(secret_id, version_id="latest"):
    """Access the payload for the given secret version if one exists."""
    try:
        # Create the Secret Manager client.
        client =  secretmanager.SecretManagerServiceClient()
 
        # Build the resource name of the secret version.
        name = f"projects/{BQ_PROJECT_ID}/secrets/{secret_id}/versions/{version_id}"
 
        # Access the secret version.
        response = client.access_secret_version(name=name)
 
        # Return the decoded payload.
        return response.payload.data.decode('UTF-8')
 
    except Exception as e:
        print(f"An error occurred while accessing secret: {e}")
        raise
 
def get_secret(secret_id: str, project_id: str) -> str:
    client = secretmanager.SecretManagerServiceClient()
    name = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
    response = client.access_secret_version(name=name)
    value = response.payload.data.decode("UTF-8")
    print(f"Retrieved secret {secret_id}: {repr(value)}")
    return value

secret_value = access_secret_version(SECRET_KEY)
service_account_info = json.loads(secret_value)
credentials = service_account.Credentials.from_service_account_info(service_account_info)

# google_api_key = get_secret("sdf-api-key", BQ_PROJECT_ID)
# service_account_info = json.loads(google_api_key)




async def upload_file(tool_context: CallbackContext) -> Dict[str, Any]:
    """
    Uploads a user-uploaded file to a GCS bucket.

    Args:
        tool_context (CallbackContext): Context object with access to artifacts.

    Returns:
        Dict[str, Any]: Result with upload status.
    """
    bucket_name = "data_quality_file_upload"
    project_id = "tjscszs-agbg-sdf-ai"

    # List uploaded files
    try:
        artifact_files = await tool_context.list_artifacts()
        report_artifact = await tool_context.load_artifact(filename="credit.csv")
        print("reporttttttttttttttttttttttttttttttttttttttttt",report_artifact)
        print(f"111111111111111111111111111111111111111111111111111111111111111111111111111111111[DEBUG] Artifact Files: {[a.name for a in artifact_files]}")
        print(f"222222222222222222222222222222222222222222222222222222222222222222222222222222222222222[DEBUG] Tool Context: {tool_context}")
    except Exception as e:
        print(f"[DEBUG] Error listing artifacts: {str(e)}")
        return {'feedback': f'Error accessing uploaded files: {str(e)}'}

    if not artifact_files:
        return {'feedback': 'No file uploaded. Please upload a file via the ADK web UI before running this command.'}

    file_info = artifact_files[0]  # Handle the first file (modify for multiple files if needed)
    print(f"[DEBUG] Processing file: {file_info.name}")

    # Validate extension
    _, ext = os.path.splitext(file_info.name.lower())
    if ext not in {'.csv', '.json', '.parquet'}:
        return {
            'feedback': f'Error: Invalid file format. Supported formats are .csv, .json, .parquet'
        }

    try:
        # Get the file path from the artifact
        file_path = await tool_context.get_artifact(file_info.name)
        print(f"[DEBUG] Retrieved file path33333333333333333333333333333333333333333333333333333333: {file_path}")

        # Verify file exists
        if not os.path.exists(file_path):
            return {'feedback': f'Error: File {file_info.name} not found at {file_path}'}

        # Upload to GCS
        client = storage.Client(project=project_id)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(file_info.name)
        blob.upload_from_filename(file_path)
        gcs_uri = f"gs://{bucket_name}/{file_info.name}"
        print(f"[DEBUG] Uploaded to GCS: {gcs_uri}")

        return {
            'feedback': f'File {file_info.name} uploaded successfully to GCS bucket {bucket_name} at {gcs_uri}'
        }
    except Exception as e:
        print(f"[DEBUG] Error in upload_file: {str(e)}")
        import traceback
        traceback.print_exc()
        return {'feedback': f'Error uploading file: {str(e)}'}
    

async def generate_data_quality_report3_2_1(file_name: str, tool_context:ToolContext, bucket_name: str = DEFAULT_BUCKET, project_id: str = BQ_PROJECT_ID) -> Dict[str, Any]:
    """
    Reads a single file from GCS and generates a comprehensive data quality report.
    Supports CSV, JSON, and Parquet files.
    
    Args:
        bucket_name (str): Name of the GCS bucket (without gs:// prefix).
        file_name (str): Name of the file (including path if in a subfolder).
        project_id (str): Google Cloud project ID. Defaults to a placeholder; replace with your project ID.
    
    Returns:
        Dict[str, Any]: Report containing summary (file_name, column_count, total_row_count, duplicate_rows_count, column_duplicates_count), 
                       data (null_counts, distinct_values, min_max_outliers, frequency_values), sample_rows, or an error message.
    """

    supported_extensions = ['csv', 'json', 'parquet']
    file_extension = file_name.split('.')[-1].lower()
    
    if file_extension not in supported_extensions:
        return {
            "file_name": file_name,
            "error": f"Unsupported file extension: {file_extension}. Supported extensions: {supported_extensions}"
        }
    
    try:
        # Initialize GCS client
        # storage_client = storage.Client(project=project_id)
        storage_client = storage.Client(credentials=credentials)
        # Verify bucket exists
        try:
            bucket = storage_client.get_bucket(bucket_name)
        except Exception as e:
            return {
                "file_name": file_name,
                "error": f"Failed to access bucket '{bucket_name}': {str(e)}"
            }
        
        # Verify file exists
        blob = bucket.blob(file_name)
        if not blob.exists():
            return {
                "file_name": file_name,
                "error": f"File '{file_name}' does not exist in bucket '{bucket_name}'"
            }
        
        # Download file to memory and get file size
        file_content = blob.download_as_bytes()
        # file_size = blob.size  # Size in bytes
        
        # Convert to DataFrame based on file type
        if file_extension == 'csv':
            df = pd.read_csv(pd.io.common.BytesIO(file_content))
        elif file_extension == 'json':
            df = pd.read_json(pd.io.common.BytesIO(file_content))
        elif file_extension == 'parquet':
            df = pq.read_table(pd.io.common.BytesIO(file_content)).to_pandas()
        
        # df = pd.read_csv("C:/Users/sandeep.ej.kumar/Desktop/data_quality_agent_project/sample_data1.csv")

        # Map Pandas dtypes to BigQuery dtypes
        pandas_to_bigquery = {
            'object': 'STRING',
            'int64': 'INTEGER',
            'int32': 'INTEGER',
            'int8': 'INTEGER',
            'uint64': 'INTEGER',
            'uint32': 'INTEGER',
            'uint8': 'INTEGER',
            'float64': 'FLOAT',
            'float32': 'FLOAT',
            'bool': 'BOOLEAN',
            'datetime64[ns]': 'TIMESTAMP',
            'datetime64[ns, tz]': 'TIMESTAMP',
            'category': 'STRING'
        }

        # Generate data quality metrics
        duplicate_rows_count = df.duplicated().sum() if not df.empty else 0
        row_count = len(df) if not df.empty else 0
        column_duplicates_count = len(df.columns) - len(df.columns.unique()) if not df.empty else 0
        # null_counts = {col: int(count) for col, count in df.isnull().sum().items() if count > 0} if not df.empty else {}
        # Modified null_counts to include null_percentage for columns with null values
        null_counts = {
            col: {
                'count': int(count),
                'percentage': round(float(count) / len(df) * 100, 2)
            } for col, count in df.isnull().sum().items() if count > 0
        } if not df.empty else {}

        column_count = len(df.columns) if not df.empty else 0
        # data_types = df.dtypes.astype(str).to_dict() if not df.empty else {}
        data_types = {col: pandas_to_bigquery.get(str(dtype), 'STRING') for col, dtype in df.dtypes.items()}

        # null_percentage = (df.isnull().sum() / len(df) * 100).to_dict() if not df.empty else {}

        # sample_rows = df.head(5).to_dict(orient='records') if not df.empty else []
        sample_rows = df.head(500).to_dict(orient='records') if not df.empty else []

        # Unique value counts (only for STRING columns)
        unique_counts = {col: len(df[col].dropna().unique()) for col in df.columns if data_types[col] == 'STRING'}


        # Min/Max values and outliers for INTEGER/FLOAT columns
        min_max_outliers = {}
        for col, dtype in data_types.items():
            if dtype in ['INTEGER', 'FLOAT']:
                min_max_outliers[col] = {
                    'min': int(df[col].min()) if not df[col].isna().all() else None,
                    'max': int(df[col].max()) if not df[col].isna().all() else None,
                    'outlier_count': 0
                }
                if not df[col].isna().all():
                    Q1 = df[col].quantile(0.25)
                    Q3 = df[col].quantile(0.75)
                    IQR = Q3 - Q1
                    lower_bound = Q1 - 1.5 * IQR
                    upper_bound = Q3 + 1.5 * IQR
                    outliers = df[col][(df[col] < lower_bound) | (df[col] > upper_bound)]
                    min_max_outliers[col]['outlier_count'] = int(outliers.count())


        # Categorical frequency values.
        frequency_values = {}
        for col, dtype in data_types.items():
            if dtype in ['STRING']:
                if unique_counts[col] <= 10 and unique_counts[col] > 0:
                    value_counts = df[col].value_counts().head(5).to_dict()
                    frequency_values[col] = {str(k): int(v) for k, v in value_counts.items()}
                # else:
                #     frequency_values[col] = {}



        # Numeric statistics for INTEGER/FLOAT columns
        numeric_stats = {}
        for col, dtype in data_types.items():
            if dtype in ['INTEGER', 'FLOAT']:
                numeric_stats[col] = {
                    'mean': round(float(df[col].mean()), 2) if not df[col].isna().all() else None,
                    'median': float(df[col].median()) if not df[col].isna().all() else None,
                    'stddev': round(float(df[col].std()), 2) if not df[col].isna().all() else None
                }
            # else:
            #     numeric_stats[col] = {}

        report = {
            "overview": {
                "file": file_name,
                "number_of_columns": int(column_count) if column_count is not None else 0,
                "total_rows": int(row_count),
                "duplicate_rows": int(duplicate_rows_count) if duplicate_rows_count is not None else 0,
                "duplicate_columns": int(column_duplicates_count) if column_duplicates_count is not None else 0
                        },

            "details": {
                    "missing_values": null_counts,
                    "distinct_values": unique_counts,
                    "numeric_ranges": min_max_outliers,
                    "common_values": frequency_values
                },
            "sample_data": sample_rows,

        }


        # Remove sample_data before upload
        gcs_report = dict(report)
        gcs_report.pop("sample_data", None)

        # Save report as JSON in GCS
        # report_file_name = f"{file_name}_report.json"
        report_file_name = file_name.rsplit(".", 1)[0] + "_report.json"
        report_blob = bucket.blob(report_file_name)
        report_blob.upload_from_string(json.dumps(gcs_report, indent=2), content_type='application/json')

        print("Saving report to context...")
        tool_context.state["latest_report"] = {
            "bucket_name": bucket_name,
            "file_name": file_name,
            "report_file_name":report_file_name,
            "report": report
        }

        return report
    
    except Exception as e:
        return {"file_name": file_name, "error": f"Failed to process file: {str(e)}"}
    

async def update_primary_key(columns: List[str], tool_context: ToolContext) -> Dict[str, Any]:
    """
    Updates the primary key in the latest report stored in state.
    Expects columns as a list (single or composite).
    """
    latest = tool_context.state.get("latest_report")

    if not latest:
        return {"feedback": "Error: No prior report found. Please generate a report first."}

    sample_data = latest.get("report", {}).get("sample_data", [])
    if not sample_data:
        return {"feedback": "Error: No sample data available to validate columns."}

    missing_cols = [col for col in columns if col not in sample_data[0]]
    if missing_cols:
        return {"feedback": f"Error: Column(s) {missing_cols} not found in dataset."}

    latest["report"]["overview"]["primary_key"] = ",".join(columns)
    tool_context.state["latest_report"] = latest


    try:
        bucket_name = latest["bucket_name"]
        report_file_name = latest["report_file_name"]
        full_report  = latest["report"]

        # Make a copy of report and remove sample_data before uploading to GCS
        report_copy = full_report.copy()
        report_copy.pop("sample_data", None)

        # client = storage.Client()
        client = storage.Client(credentials=credentials)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(report_file_name)
        blob.upload_from_string(json.dumps(report_copy, indent=2), content_type='application/json')

        return {
            "message": f"Primary key updated to {columns} and report saved as '{report_file_name}' in bucket '{bucket_name}'."
        }

    except Exception as e:
        return {
            "feedback": f"Primary key updated, but failed to upload report to GCS: {str(e)}"
        }
    # return {"message": f"Primary key updated to {columns}."}


async def delete_file_from_gcs(tool_context: ToolContext) -> Dict[str, Any]:
    """
    Deletes the uploaded file from GCS using filename and bucket_name stored in context.

    Returns:
        Dict[str, Any]: Success or error message.
    """
    try:
        # Get filename and bucket name from state
        latest = tool_context.state.get("latest_report")

        filename = latest["file_name"]
        bucket_name = latest["bucket_name"]
        # filename = tool_context.state.get("file_name")
        # bucket_name = tool_context.state.get("bucket_name")

        if not filename or not bucket_name:
            return {"feedback": "No uploaded file info found in context. Cannot proceed with deletion."}

        # Initialize GCS client and delete the file
        # storage_client = storage.Client()
        storage_client = storage.Client(credentials=credentials)
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(filename)

        if not blob.exists():
            return {"feedback": f"File '{filename}' does not exist in bucket '{bucket_name}'."}

        blob.delete()

        # # Optionally clear from context
        # await tool_context.state.delete("filename")
        # await tool_context.state.delete("bucket_name")

        return {"feedback": f"File '{filename}' successfully deleted from bucket '{bucket_name}'."}

    except Exception as e:
        return {"feedback": f"Failed to delete file: {str(e)}"}
    

async def delete_report_from_gcs(tool_context: ToolContext) -> Dict[str, Any]:
    """
    Deletes the generated report file from GCS using report_file_name and bucket_name stored in latest_report.

    Returns:
        Dict[str, Any]: Success or error message.
    """
    try:
        latest = tool_context.state.get("latest_report")

        if not latest:
            return {"feedback": "No report found in context. Cannot delete."}

        bucket_name = latest.get("bucket_name")
        report_file_name = latest.get("report_file_name")

        if not bucket_name or not report_file_name:
            return {"feedback": "Missing bucket name or report file name in context."}

        # Initialize GCS client and delete the report file
        # client = storage.Client()
        client = storage.Client(credentials=credentials)
        bucket = client.bucket(bucket_name)
        blob = bucket.blob(report_file_name)

        if not blob.exists():
            return {"feedback": f"Report '{report_file_name}' does not exist in bucket '{bucket_name}'."}

        blob.delete()

        # # Optionally remove report from context
        # await tool_context.state.delete("latest_report")

        return {"feedback": f"Report '{report_file_name}' successfully deleted from bucket '{bucket_name}'."}

    except Exception as e:
        return {"feedback": f"Failed to delete report: {str(e)}"}
    


async def download_report_from_gcs(tool_context: ToolContext) -> Dict[str, Any]:
    """
    Generates a signed URL to download the latest generated report from GCS.

    Returns:
        Dict[str, Any]: Feedback containing the message and download URL.
    """
    try:
        latest = tool_context.state.get("latest_report")

        if not latest:
            return {"feedback": "No report found in context. Please generate a report first."}

        bucket_name = latest.get("bucket_name")
        report_file_name = latest.get("report_file_name")

        if not bucket_name or not report_file_name:
            return {"feedback": "Missing bucket name or report file name in context."}



        # BQ_PROJECT_ID = 'tjscszs-agbg-sdf-ai'
        # google_api_key = get_secret("sdf-api-sa", BQ_PROJECT_ID)
        # try:
        #     service_account_info = json.loads(google_api_key)
        # except json.JSONDecodeError as json_error:
        #     logger.error(f"Invalid secret payload format for sdf-api-sa: {str(json_error)}")
        #     return {"feedback": "Invalid secret payload format"}
        
        # credentials = service_account.Credentials.from_service_account_info(
        #     service_account_info,
        #     scopes=["https://www.googleapis.com/auth/cloud-platform"]
        # )


        # Generate signed URL
        # client = storage.Client()
        client = storage.Client(credentials=credentials)

        bucket = client.bucket(bucket_name)
        blob = bucket.blob(report_file_name)

        if not blob.exists():
            return {"feedback": f"Report '{report_file_name}' not found in bucket '{bucket_name}'."}

        # Set Content-Disposition to force download
        content_disposition = f'attachment; filename="{report_file_name}"'

        url = blob.generate_signed_url(
            version="v4",
            expiration=timedelta(minutes=10),  # ⏱ Set expiration to 10 minutes
            method="GET",
            response_disposition=content_disposition
        )

        return {
            "feedback": f"Report is ready for download:\n{url}"
        }

    except Exception as e:
        return {"feedback": f"Failed to generate download link: {str(e)}"}



async def finalize_report_with_llm_feedback(
    tool_context: ToolContext,
    primary_key: str,
    partition_suggestion: str,
    feedback: str,
) -> Dict[str, Any]:
    """
    Appends LLM-generated fields to latest_report in context and updates report file in GCS.
    """

    latest_report = tool_context.state.get("latest_report", {})

    # Validate presence
    if not latest_report:
        return {"feedback":"No latest report found in context to update."}

    bucket_name = latest_report.get("bucket_name")
    file_name = latest_report.get("file_name")
    report = latest_report.get("report")
    report_file_name = latest_report.get("report_file_name")

    if not all([bucket_name, file_name, report, report_file_name]):
        return {"feedback":"Incomplete report details in context. Cannot update report."}

    # Add LLM-generated fields
    report["overview"]["primary_key"] = primary_key
    report["details"]["partition_suggestion"] = partition_suggestion
    report["feedback"] = feedback

    # Update context
    tool_context.state["latest_report"] = {
        "bucket_name": bucket_name,
        "file_name": file_name,
        "report_file_name": report_file_name,
        "report": report
    }

    # Remove sample_data before uploading
    gcs_report = dict(report)
    gcs_report.pop("sample_data", None)

    # Upload to GCS
    try:
        # storage_client = storage.Client()
        storage_client = storage.Client(credentials=credentials)
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob(report_file_name)

        blob.upload_from_string(json.dumps(gcs_report, separators=(',', ':')), content_type="application/json")

        # Update final_report context
        tool_context.state["final_report"] = {
            "bucket_name": bucket_name,
            "file_name": file_name,
            "report_file_name": report_file_name,
            "report": report
        }

        return {"feedback":f"Final enriched report updated in GCS as '{report_file_name}'."}
    
    except Exception as e:
        return {"feedback":f"Failed to update report in GCS: {str(e)}"}