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

@app.route('/extract-job-info', methods=['POST'])
async def extract_job_info():
    """
    Accepts a URL in a JSON payload, navigates to it, takes a screenshot,
    and uses a visual AI to extract job posting information.
    """
    data = request.json
    url = data.get('url')
    # The 'task' could be a multi-step instruction for a more advanced agent
    task = data.get('task', 'Extract job posting information from this page.')

    if not url:
        return jsonify({"error": "URL is required"}), 400

    try:
        # 1. PERCEIVE: Use a headless browser to take a screenshot of the current state
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            page = await browser.new_page()
            await page.goto(url, wait_until="networkidle")
            screenshot_bytes = await page.screenshot(full_page=True)
            await browser.close()

        # 2. DECIDE: Prepare a goal-oriented prompt for the AI model
        model = genai.GenerativeModel('gemini-pro-vision')
        prompt = f"""
        You are a web automation agent. Your high-level goal is: "{task}"
        Based on the provided screenshot, what is the single next action to take to progress towards this goal?

        Your possible actions are:
        1. CLICK: If you need to click a link, button, or other element.
        2. TYPE: If you need to enter text into a form field.
        3. EXTRACT: If the information required by the goal is fully visible on the page.

        Respond with a single JSON object describing the action.
        - For CLICK: {{"action": "CLICK", "target_description": "A clear, unique description of the element to click. e.g., 'the link with text `Careers` in the header.'"}}
        - For TYPE: {{"action": "TYPE", "target_description": "Description of the input field", "text_to_type": "The text you want to enter."}}
        - For EXTRACT: {{"action": "EXTRACT", "data": {{"job_title": "...", "company_name": "...", "location": "...", "job_description": "..."}}}}
        """

        # Get the AI's decision
        response = await model.generate_content_async([prompt, {'mime_type': 'image/png', 'data': screenshot_bytes}])

        # 4. Clean and parse the AI's decision from its response
        cleaned_response = response.text.strip().replace("```json", "").replace("```", "")
        action_plan = json.loads(cleaned_response)

        # 5. ACT (Conceptual): In a real agent, you would now execute this action.
        # For this example, we return the AI's plan to the client.
        # The client-side or another service would then use Playwright to execute the action
        # and loop back, sending a new screenshot.

        return jsonify({"status": "action_required", "plan": action_plan})

    except Exception as e:
        print(f"An error occurred: {e}")
        return jsonify({"error": "Failed to extract information", "details": str(e)}), 500


if __name__ == "__main__":
    # Cloud Run injects the PORT environment variable
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port)