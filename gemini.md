
# Gemini LLM Integration Strategy

This document outlines the strategy for integrating a Gemini-family Large Language Model (LLM) within the Unstructured Data Platform. The platform's air-gapped constraint is the primary consideration in this design.

## 1. Role in the Platform

The Gemini model serves as the engine for intelligent data processing and automated labeling in the **Gold layer**. Its primary roles would be:

*   **Automated Labeling:** Generating initial labels, summaries, or classifications for the processed data, which can then be reviewed by human annotators.
*   **Data Synthesis:** Creating synthetic data for instruction tuning based on the content extracted in the Silver layer. For example, generating question-answer pairs from a document.
*   **Content-based Routing:** Performing advanced classification to determine the final purpose or destination of the processed data.

## 2. Air-Gapped Operational Model

Direct calls to a public cloud-based Gemini API are not possible. Integration must be achieved through one of the following air-gapped compliant methods:

### Model A: On-Premises or Local Model Inference

This is the most secure and recommended approach.

1.  **Local Deployment:** A compatible version of a Gemini-like model (or another powerful open-source model) is deployed on-premises within the same secure network as the data platform.
2.  **Inference Server:** The model is served via a dedicated inference server (e.g., Triton Inference Server, vLLM, or a custom Flask/FastAPI wrapper).
3.  **API Interaction:** The `AssetProcessor` in `plugins/processors.py` is modified to make a standard HTTP request to this internal inference server endpoint instead of a public API.

### Model B: Proxied and Vetted API Access

If a local model is not feasible, access to an external model must be strictly controlled.

1.  **Dedicated Proxy:** A single, highly-monitored API proxy is established in a DMZ.
2.  **Strict Firewall Rules:** Only the machine hosting the Airflow workers is permitted to communicate with this proxy. All other outbound traffic is blocked.
3.  **Data Minimization:** The `AssetProcessor` would be configured to only send the necessary data (e.g., the extracted text from the Silver layer) to the proxy, never raw file content or sensitive metadata.

## 3. Implementation in `processors.py`

The `process_to_gold` method in the `AssetProcessor` class is where this integration would occur. Currently, it contains a mock interaction.

### Current Mock Implementation:

```python
# MOCK interaction with Label Studio
self._update_asset_status(asset_id, 'LABELING')

if isinstance(silver_data, str): # Document text
    instruction_record = {
        "instruction": "Summarize the following document.",
        "input": silver_data,
        "output": "" # To be filled by a human labeler
    }
```

### Future Gemini-Powered Implementation:

This mock logic would be replaced with a function call that interacts with the local Gemini inference server.

```python
# In process_to_gold method:
self._update_asset_status(asset_id, 'LABELING')

# 1. Get processed content from Silver layer
response = self.minio_client.get_object("data-lake", silver_key)
silver_data = ujson.load(response)

# 2. Generate prompt for Gemini
if isinstance(silver_data, str):
    prompt = f"Based on the following text, generate three relevant questions and their answers in JSON format.\n\nText: {silver_data}"
    
    # 3. Call the internal Gemini inference service
    gemini_output = self._call_gemini_inference_service(prompt)
    
    # 4. Format the output as a .jsonl record
    instruction_record = {
        "instruction": "Generate question-answer pairs from the input text.",
        "input": silver_data,
        "output": gemini_output # The structured JSON from the model
    }
else:
    # Handle metadata-only assets
    instruction_record = { ... }

# ... (upload to Gold layer)
```

```python
# New helper method in AssetProcessor class:
def _call_gemini_inference_service(self, prompt: str) -> dict:
    """
    Calls the internally hosted Gemini model endpoint.
    """
    try:
        response = requests.post(
            "http://gemini-inference.internal:8080/generate",
            json={"prompt": prompt},
            timeout=120 # Set a reasonable timeout
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as e:
        logging.error(f"Failed to call Gemini inference service: {e}")
        # Return a structured error or raise a specific exception
        return {"error": "Failed to generate content from model."}

```

This approach ensures that the core air-gapped principle is maintained while allowing the platform to leverage powerful LLMs for advanced data processing tasks.
