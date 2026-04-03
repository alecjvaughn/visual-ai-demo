import pytest
from unittest.mock import patch, AsyncMock
import json
from app import app, EXTRACT_JOB_PROMPT

import httpx
# Mark all tests in this module as asyncio, as we are testing async Flask endpoints
pytestmark = pytest.mark.asyncio

@pytest.fixture
def client():
    """A test client for the app."""
    # With a native ASGI app like FastAPI, no wrapper is needed.
    # httpx can interface with it directly.
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

async def test_extract_job_info_success(client):
    """Test successful extraction from /extract-job-info."""
    mock_data = {"job_title": "Software Engineer", "company_name": "TestCorp"}
    with patch('app._extract_data_with_visual_ai', new_callable=AsyncMock, return_value=mock_data) as mock_extract:
        response = await client.post('/extract-job-info', json={'url': 'http://example.com'})

        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'success'
        assert data['data'] == mock_data
        mock_extract.assert_awaited_once_with('http://example.com', EXTRACT_JOB_PROMPT)

async def test_extract_job_info_no_url(client):
    """Test /extract-job-info failure when URL is missing."""
    response = await client.post('/extract-job-info', json={"other_field": "value"})
    assert response.status_code == 422  # FastAPI uses 422 for validation errors
    data = response.json()
    assert data['detail'][0]['type'] == 'missing'
    assert data['detail'][0]['loc'] == ['body', 'url']

async def test_extract_job_info_exception(client):
    """Test /extract-job-info failure on internal exception."""
    with patch('app._extract_data_with_visual_ai', new_callable=AsyncMock, side_effect=Exception("Test error")):
        response = await client.post('/extract-job-info', json={'url': 'http://example.com'})
        assert response.status_code == 500
        data = response.json()
        assert 'Failed to extract information' in data['error']

async def test_analyze_job_fit_success(client):
    """Test successful analysis from /analyze-job-fit."""
    mock_job_data = {"job_description": "A great job"}
    mock_analysis = {"fit_score": 90, "recommendation": "APPLY"}

    # Mock the response from the text-based AI model
    mock_gemini_pro_response = AsyncMock()
    mock_gemini_pro_response.text = json.dumps(mock_analysis)

    # Mock the GenerativeModel class instance that will be created
    mock_generative_model_instance = AsyncMock()
    mock_generative_model_instance.generate_content_async.return_value = mock_gemini_pro_response

    with patch('app._extract_data_with_visual_ai', new_callable=AsyncMock, return_value=mock_job_data) as mock_extract, \
         patch('app.genai.GenerativeModel', return_value=mock_generative_model_instance) as mock_gen_model:

        response = await client.post('/analyze-job-fit', json={'url': 'http://example.com', 'profile_text': 'My profile'})

        assert response.status_code == 200
        data = response.json()
        assert data['status'] == 'success'
        assert data['analysis'] == mock_analysis

        # Verify our mocks were called correctly
        mock_extract.assert_awaited_once_with('http://example.com', EXTRACT_JOB_PROMPT)
        mock_gen_model.assert_called_with('gemini-pro')
        mock_generative_model_instance.generate_content_async.assert_awaited_once()

async def test_analyze_job_fit_no_url_or_profile(client):
    """Test /analyze-job-fit failure when URL or profile is missing."""
    # Case 1: Missing profile_text
    response_no_profile = await client.post('/analyze-job-fit', json={'url': 'http://example.com'}) 
    assert response_no_profile.status_code == 422
    data_no_profile = response_no_profile.json()
    assert data_no_profile['detail'][0]['type'] == 'missing'
    assert data_no_profile['detail'][0]['loc'] == ['body', 'profile_text']

    # Case 2: Missing url
    response_no_url = await client.post('/analyze-job-fit', json={'profile_text': 'My profile'})
    assert response_no_url.status_code == 422
    data_no_url = response_no_url.json()
    assert data_no_url['detail'][0]['type'] == 'missing'
    assert data_no_url['detail'][0]['loc'] == ['body', 'url']

async def test_analyze_job_fit_no_description_extracted(client):
    """Test /analyze-job-fit when visual extraction fails to find a description."""
    mock_job_data = {"job_description": ""}  # Simulate extracting an empty description
    with patch('app._extract_data_with_visual_ai', new_callable=AsyncMock, return_value=mock_job_data):
        response = await client.post('/analyze-job-fit', json={'url': 'http://example.com', 'profile_text': 'My profile'})
        assert response.status_code == 400
        data = response.json()
        assert 'Could not extract a job description' in data['error']

async def test_analyze_job_fit_exception(client):
    """Test /analyze-job-fit failure on internal exception."""
    with patch('app._extract_data_with_visual_ai', new_callable=AsyncMock, side_effect=Exception("Test error")):
        response = await client.post('/analyze-job-fit', json={'url': 'http://example.com', 'profile_text': 'My profile'})
        assert response.status_code == 500
        data = response.json()
        assert 'Failed to analyze job fit' in data['error']