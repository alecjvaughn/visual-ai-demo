import os
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from google.cloud import secretmanager
from playwright.async_api import async_playwright
import google.generativeai as genai
import json
from pathlib import Path

app = FastAPI()

def get_gemini_api_key() -> str | None:
    """
    Retrieves the Gemini API key from Google Secret Manager.
    Falls back to an environment variable for local development if needed.
    """
    try:
        project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
        if not project_id:
            print("WARNING: GOOGLE_CLOUD_PROJECT not set. Falling back to GEMINI_API_KEY env var.")
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError("Neither GOOGLE_CLOUD_PROJECT nor GEMINI_API_KEY env vars are set.")
            return api_key

        client = secretmanager.SecretManagerServiceClient()
        name = f"projects/{project_id}/secrets/gemini-api-key/versions/latest"
        response = client.access_secret_version(name=name)
        return response.payload.data.decode("UTF-8")
    except Exception as e:
        print(f"FATAL: Could not load GEMINI_API_KEY. AI features will not work. Error: {e}")
        return None

# --- CONFIGURATION ---
APP_DIR = Path(__file__).parent
GEMINI_API_KEY = get_gemini_api_key()

# Configure the Gemini client
if GEMINI_API_KEY:
    genai.configure(api_key=GEMINI_API_KEY)
else:
    print("WARNING: Gemini API key is not configured. AI-related endpoints will fail.")

# Pydantic models for request body validation
class UrlPayload(BaseModel):
    url: str

class JobFitPayload(BaseModel):
    url: str
    profile_text: str

@app.get('/')
def home():
    return {"message": "Hello from FastAPI inside Docker!"}

@app.get('/app', response_class=FileResponse)
def serve_app():
    return APP_DIR / "public" / "index.html"

async def _extract_data_with_visual_ai(url: str, task_prompt: str) -> dict:
    """
    A helper function to perform the visual extraction.
    Navigates to a URL, takes a screenshot, and asks Gemini Vision to extract data.
    """
    # 1. PERCEIVE: Use a headless browser to take a screenshot
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page()
        await page.goto(url, wait_until="networkidle")
        screenshot_bytes = await page.screenshot(full_page=True)
        await browser.close()

    # 2. DECIDE/EXTRACT: Prepare the prompt for the vision model
    model = genai.GenerativeModel('gemini-pro-vision')

    # 3. Get the AI's response
    response = await model.generate_content_async([task_prompt, {'mime_type': 'image/png', 'data': screenshot_bytes}])

    # 4. Clean and parse the JSON response from the model
    cleaned_response = response.text.strip().replace("```json", "").replace("```", "")
    return json.loads(cleaned_response)


EXTRACT_JOB_PROMPT = """
From this screenshot of a job posting, identify and extract the following details:
- job_title
- company_name
- location
- job_description (the full text)

Return the data as a clean JSON object. If a field is not found, use null.
"""

@app.post('/extract-job-info')
async def extract_job_info(payload: UrlPayload):
    """
    Accepts a URL in a JSON payload, navigates to it, takes a screenshot,
    and uses a visual AI to extract job posting information.
    """
    try:
        # Call the refactored helper function to get job data
        extracted_data = await _extract_data_with_visual_ai(payload.url, EXTRACT_JOB_PROMPT)
        return {"status": "success", "data": extracted_data}

    except Exception as e:
        print(f"An error occurred: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "Failed to extract information", "details": str(e)},
        )

@app.post('/analyze-job-fit')
async def analyze_job_fit(payload: JobFitPayload):
    """
    Accepts a job URL and a user profile, extracts job info,
    and uses an AI to analyze the fit.
    """ 
    try:
        # === STEP 1: Extract job data using the visual AI helper === 
        job_data = await _extract_data_with_visual_ai(payload.url, EXTRACT_JOB_PROMPT)
        job_description = job_data.get('job_description', '')

        if not job_description:
            return JSONResponse(
                status_code=400,
                content={"error": "Could not extract a job description from the URL."},
            )

        # === STEP 2: Reason about the fit using a text-based AI ===
        model = genai.GenerativeModel('gemini-pro')
        analysis_prompt = f"""
        You are an expert career coach and resume analyst. Your task is to analyze a job description against a candidate's profile and determine the fit.

        **Candidate Profile:**
        ---
        {payload.profile_text}
        ---

        **Job Description:**
        ---
        {job_description}
        ---

        **Analysis Instructions:**
        1.  **Compare Skills & Experience:** Analyze how the candidate's skills and experience align with the job requirements.
        2.  **Provide a Fit Score:** Give a numerical score from 0 to 100.
        3.  **List Pros and Cons:** List key reasons for and against the candidate being a good fit.
        4.  **Make a Recommendation:** Recommend "APPLY" or "SKIP".

        **Output Format:** Respond with a single, clean JSON object with the structure:
        {{"fit_score": <number>, "pros": ["<string>"], "cons": ["<string>"], "recommendation": "<APPLY|SKIP>", "summary": "<A brief one-sentence summary>"}}
        """
        response = await model.generate_content_async(analysis_prompt)
        analysis_result = json.loads(response.text)

        return {"status": "success", "analysis": analysis_result}

    except Exception as e:
        print(f"An error occurred during analysis: {e}")
        return JSONResponse(
            status_code=500,
            content={"error": "Failed to analyze job fit", "details": str(e)},
        )


if __name__ == "__main__":
    import uvicorn
    # Cloud Run injects the PORT environment variable
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)