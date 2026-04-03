import os
from flask import Flask, request, jsonify, send_from_directory
import requests
from google.cloud import firestore
import asyncio
from playwright.async_api import async_playwright
import google.generativeai as genai
import json

app = Flask(__name__)
db = firestore.Client()

# CONFIGURATION (Store these in Google Secret Manager, not code)
# NOTE: You would need to add GEMINI_API_KEY to your environment variables
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
MAILGUN_DOMAIN = os.environ.get("MAILGUN_DOMAIN")
MAILGUN_API_KEY = os.environ.get("MAILGUN_API_KEY")

# Configure the Gemini client
genai.configure(api_key=GEMINI_API_KEY)

# Add this route to handle the root URL
@app.route('/')
def home():
    return "Hello from Flask inside Docker!", 200

@app.route('/app')
def serve_app():
    return send_from_directory('public', 'index.html')

@app.route('/send', methods=['POST'])
def send_email():
    """
    Replaces SMTP Sending.
    Accepts JSON payload from your frontend and relays via API.
    """
    data = request.json
    
    # 1. Send via Relay (Bypasses Port 25 Block)
    response = requests.post(
        f"https://api.mailgun.net/v3/{MAILGUN_DOMAIN}/messages",
        auth=("api", MAILGUN_API_KEY),
        data={"from": f"Admin <mail@{MAILGUN_DOMAIN}>",
              "to": data['to'],
              "subject": data['subject'],
              "text": data['body']}
    )
    
    return jsonify({"status": "sent", "provider_response": response.status_code})

@app.route('/incoming', methods=['POST'])
def receive_email():
    """
    Replaces IMAP/POP3.
    Receives parsed email JSON via Webhook from Mailgun/SendGrid.
    """
    # 1. Parse the incoming webhook data
    sender = request.form.get('sender')
    subject = request.form.get('subject')
    body_plain = request.form.get('body-plain')

    # 2. Store in Firestore (Replaces Maildir storage)
    doc_ref = db.collection('inbox').document()
    doc_ref.set({
        'from': sender,
        'subject': subject,
        'body': body_plain,
        'received_at': firestore.SERVER_TIMESTAMP
    })

    return "Email Received and Stored", 200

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

@app.route('/extract-job-info', methods=['POST'])
async def extract_job_info():
    """
    Accepts a URL in a JSON payload, navigates to it, takes a screenshot,
    and uses a visual AI to extract job posting information.
    """
    data = request.json
    url = data.get('url')

    if not url:
        return jsonify({"error": "URL is required"}), 400

    try:
        # Call the refactored helper function to get job data
        extracted_data = await _extract_data_with_visual_ai(url, EXTRACT_JOB_PROMPT)
        return jsonify({"status": "success", "data": extracted_data})

    except Exception as e:
        print(f"An error occurred: {e}")
        return jsonify({"error": "Failed to extract information", "details": str(e)}), 500

@app.route('/analyze-job-fit', methods=['POST'])
async def analyze_job_fit():
    """
    Accepts a job URL and a user profile, extracts job info,
    and uses an AI to analyze the fit.
    """
    data = request.json
    url = data.get('url')
    profile_text = data.get('profile_text') # e.g., the text from a resume

    if not url or not profile_text:
        return jsonify({"error": "URL and profile_text are required"}), 400

    try:
        # === STEP 1: Extract job data using the visual AI helper ===
        job_data = await _extract_data_with_visual_ai(url, EXTRACT_JOB_PROMPT)
        job_description = job_data.get('job_description', '')

        if not job_description:
            return jsonify({"error": "Could not extract a job description from the URL."}), 400

        # === STEP 2: Reason about the fit using a text-based AI ===
        model = genai.GenerativeModel('gemini-pro')
        analysis_prompt = f"""
        You are an expert career coach and resume analyst. Your task is to analyze a job description against a candidate's profile and determine the fit.

        **Candidate Profile:**
        ---
        {profile_text}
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

        return jsonify({"status": "success", "analysis": analysis_result})

    except Exception as e:
        print(f"An error occurred during analysis: {e}")
        return jsonify({"error": "Failed to analyze job fit", "details": str(e)}), 500


if __name__ == "__main__":
    # Cloud Run injects the PORT environment variable
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)