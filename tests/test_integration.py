import pytest
import httpx
import os
from urllib.parse import quote
from app import app

# Mark all tests in this module as 'integration' and 'asyncio'
pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    # Automatically skip these tests if the necessary secrets/keys aren't configured
    # This allows `pytest` to run without failing in environments without keys.
    pytest.mark.skipif(
        not (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_CLOUD_PROJECT")),
        reason="Integration tests require GEMINI_API_KEY or GOOGLE_CLOUD_PROJECT to be set"
    )
]

@pytest.fixture
def client():
    """A test client for making real requests to the app."""
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

async def test_integration_extract_job_info(client):
    """
    Performs a real integration test on the /extract-job-info endpoint.
    This test makes a REAL call to the Gemini API and uses a REAL browser.
    It will be slower and may incur costs.
    """
    # We use a self-contained `data:` URL to make the test reliable.
    # This avoids depending on an external website being up.
    job_page_html = """
    <html>
        <head><title>Test Job Posting</title></head>
        <body>
            <h1>Senior Backend Engineer</h1>
            <h2>Cloud Innovators Inc.</h2>
            <p>Location: Remote (USA)</p>
            <div>As a Senior Backend Engineer, you will build scalable cloud services.</div>
        </body>
    </html>
    """
    # The HTML must be URL-encoded to be used in a data URL.
    data_url = f"data:text/html,{quote(job_page_html)}"

    response = await client.post('/extract-job-info', json={'url': data_url})

    # Assertions
    assert response.status_code == 200
    response_data = response.json()
    assert response_data['status'] == 'success'
    
    extracted_data = response_data['data']
    assert "Senior Backend Engineer" in extracted_data.get("job_title", "")
    assert "Cloud Innovators Inc" in extracted_data.get("company_name", "")
    assert "Remote" in extracted_data.get("location", "")
    assert "scalable cloud services" in extracted_data.get("job_description", "")