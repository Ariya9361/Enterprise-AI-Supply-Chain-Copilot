from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from typing import List, Optional
import uuid
import json
import urllib.request
import urllib.error
import os
from docx import Document

RUNS_DB = {}

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def extract_with_groq(api_key: str, doc_type: str, content: str) -> dict:
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    prompt = f"""You are a precise Supply Chain AI Assistant. Extract the key information from this {doc_type} into a valid JSON object.
    
Required JSON keys based on document type:
- If PO or Invoice: "vendor" (string), "total" (number), "items" (string summarizing line items and quantities).
- If Receipt/Shipping Manifest: "carrier" (string), "received" (string summarizing quantities received), "condition" (string).

Document text:
{content}

Return ONLY a perfectly formatted JSON object without markdown wrappers."""

    data = {
        "model": "llama3-8b-8192",
        "messages": [
            {"role": "system", "content": "You are a JSON data extraction AI. Always output valid JSON object only."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"}
    }
    
    try:
        req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read().decode("utf-8"))
            content = result["choices"][0]["message"]["content"]
            return json.loads(content)
    except urllib.error.HTTPError as e:
        error_body = e.read().decode("utf-8")
        raise Exception(f"Groq API HTTP Error {e.code}: {error_body}")
    except Exception as e:
        raise Exception(f"Error calling Groq: {str(e)}")

def explain_mismatches(api_key: str, mismatches: List[str]) -> str:
    if not mismatches:
        return "All documents match perfectly based on the deterministic rules."
        
    if not api_key:
        return "The system identified discrepancies between the documents that require manual review (Mock Explanation)."
        
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    mismatch_str = "\n".join(mismatches)
    prompt = f"""As an AI Supply Chain Copilot, write a crisp 2-sentence executive summary explaining these matching discrepancies:
{mismatch_str}"""

    data = {
        "model": "llama3-8b-8192",
        "messages": [
            {"role": "system", "content": "You are an executive assistant summarizing supply chain issues clearly and concisely."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3
    }
    
    try:
        req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"), headers=headers, method="POST")
        with urllib.request.urlopen(req) as response:
            result = json.loads(response.read().decode("utf-8"))
            return result["choices"][0]["message"]["content"].strip()
    except:
        return "The AI agent identified discrepancies between the documents that require manual review."

@app.get("/health")
def health():
    return {"status": "ok"}

@app.post("/upload")
async def upload_files(
    files: List[UploadFile] = File(...),
    api_key: Optional[str] = Form(""),
    strictness: Optional[str] = Form("exact")
):
        
    extracted_po = {}
    extracted_invoice = {}
    extracted_receipt = {}
    
    for file in files:
        if not file.filename:
            continue
            
        content_bytes = await file.read()
        content_str = content_bytes.decode('utf-8', errors='ignore')
            
        name = file.filename.lower()
        doc_type = "Unknown"
        
        try:
            if "po" in name:
                doc_type = "Purchase Order"
                extracted_po = extract_with_groq(api_key, doc_type, content_str) if api_key else {"vendor": "Acme Corp", "total": 1000.0, "items": "10x Widget A @ $100.00", "raw": content_str.strip()}
            elif "inv" in name:
                doc_type = "Invoice"
                extracted_invoice = extract_with_groq(api_key, doc_type, content_str) if api_key else {"vendor": "Acme Corp", "total": 1050.0, "items": "10x Widget A @ $105.00", "raw": content_str.strip()}
            elif "receipt" in name or "manifest" in name:
                doc_type = "Receipt"
                extracted_receipt = extract_with_groq(api_key, doc_type, content_str) if api_key else {"carrier": "FastFreight", "received": "9x Widget A", "condition": "Good", "raw": content_str.strip()}
        except Exception as e:
            raise HTTPException(status_code=500, detail=str(e))
    
    mismatches = []
    
    # Deterministic matching logic
    po_total = extracted_po.get("total")
    inv_total = extracted_invoice.get("total")
    
    if po_total is not None and inv_total is not None:
        try:
            po_val = float(po_total)
            inv_val = float(inv_total)
            
            if strictness == "exact":
                if po_val != inv_val:
                    mismatches.append(f"PRICE_MISMATCH: Invoice total (${inv_val}) does not exactly match PO total (${po_val})")
            else:
                # Fuzzy match: 5% tolerance
                if abs(po_val - inv_val) > (0.05 * po_val):
                    mismatches.append(f"PRICE_MISMATCH: Invoice total (${inv_val}) exceeds 5% tolerance from PO total (${po_val})")
        except:
            mismatches.append("PRICE_MISMATCH: Could not computationally parse total numbers for comparison.")
    elif po_total or inv_total:
        mismatches.append("DATA_MISSING: Total amounts could not be extracted from both PO and Invoice.")

    # Explain mismatches
    explanation = explain_mismatches(api_key, mismatches)
    status = "MISMATCH" if mismatches else "APPROVED"
    record_id = f"RUN-{uuid.uuid4().hex[:6].upper()}"
    
    # 1. Generate Absolute Path
    base_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "reports")
    os.makedirs(base_dir, exist_ok=True)
    report_path = os.path.join(base_dir, f"{record_id}.docx")
    
    # 2. Build Word Document
    doc = Document()
    doc.add_heading('Procurement 3-Way Match Report', 0)
    doc.add_paragraph(f"Run ID: {record_id}")
    doc.add_paragraph(f"Status: {status}")
    
    doc.add_heading('Executive Summary', level=1)
    doc.add_paragraph(explanation)
    
    doc.add_heading('Mismatches', level=1)
    if mismatches:
        for m in mismatches:
            doc.add_paragraph(m, style='List Bullet')
    else:
        doc.add_paragraph("All documents match perfectly.")
        
    doc.add_heading('Extracted PO Details', level=1)
    doc.add_paragraph(f"Vendor: {extracted_po.get('vendor', 'N/A')}")
    doc.add_paragraph(f"Total: ${extracted_po.get('total', 'N/A')}")
    
    doc.add_heading('Extracted Invoice Details', level=1)
    doc.add_paragraph(f"Vendor: {extracted_invoice.get('vendor', 'N/A')}")
    doc.add_paragraph(f"Total: ${extracted_invoice.get('total', 'N/A')}")
    
    # Save document
    doc.save(report_path)
    
    # 3. Save to DB (Memory dict acting as DB storing FULL absolute path)
    run_data = {
        "record_id": record_id,
        "status": status,
        "mismatches": mismatches,
        "explanation": explanation,
        "po": extracted_po,
        "inv": extracted_invoice,
        "report_path": report_path
    }
    RUNS_DB[record_id] = run_data
    
    return {
        "record_id": record_id,
        "status": status,
        "mismatch_reasons": mismatches,
        "extracted": {
            "po": extracted_po,
            "invoice": extracted_invoice,
            "receipt": extracted_receipt
        },
        "explanation": explanation,
        "report_url": f"http://127.0.0.1:8000/report-view/{record_id}"
    }

@app.get("/report/{record_id}")
def download_report(record_id: str):
    # Retrieve report_path from DB memory
    run_row = RUNS_DB.get(record_id)
    if not run_row:
        raise HTTPException(status_code=404, detail="Report not found in DB")
        
    report_path = run_row.get("report_path")
    
    if not report_path or not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail=f"File not found at path: {report_path}")
        
    return FileResponse(
        path=report_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{record_id}.docx"
    )

@app.get("/report-view/{record_id}", response_class=HTMLResponse)
def get_report_view(record_id: str):
    run_data = RUNS_DB.get(record_id)
    if not run_data:
        return HTMLResponse("<h1>Run not found</h1>", status_code=404)
        
    status = run_data["status"]
    badge_bg = "#10b981" if status == "APPROVED" else "#ef4444"
    summary = run_data["explanation"]
    
    # Simple table logic
    po = run_data.get("po", {})
    inv = run_data.get("inv", {})
    
    po_vend = po.get("vendor", "N/A")
    inv_vend = inv.get("vendor", "N/A")
    po_tot = po.get("total", "N/A")
    inv_tot = inv.get("total", "N/A")
    
    mismatch_html = "<ul>"
    if run_data["mismatches"]:
        for m in run_data["mismatches"]:
            mismatch_html += f"<li>{m}</li>"
    else:
        mismatch_html += "<li>No mismatches found. Documents perfectly aligned.</li>"
    mismatch_html += "</ul>"
    
    html_content = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Procurement 3-Way Match Report</title>
        <style>
            body {{
                background-color: #ffffff;
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                margin: 0;
                padding: 40px 20px;
                display: flex;
                justify-content: center;
            }}
            .container {{
                max-width: 1100px;
                width: 100%;
                border-radius: 12px;
                box-shadow: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
                border: 1px solid #e2e8f0;
                padding: 40px;
            }}
            .header-row {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                border-bottom: 2px solid #f1f5f9;
                padding-bottom: 20px;
                margin-bottom: 30px;
            }}
            .header-row h1 {{ margin: 0; color: #0f172a; font-size: 24px; }}
            .badge {{
                background-color: {badge_bg};
                color: #ffffff;
                padding: 6px 14px;
                border-radius: 9999px;
                font-weight: 600;
                font-size: 14px;
                text-transform: uppercase;
                letter-spacing: 0.05em;
            }}
            .run-id {{ color: #64748b; font-size: 14px; margin-top: 5px; }}
            .section {{ margin-bottom: 30px; }}
            .section h2 {{ font-size: 18px; color: #1e293b; margin-bottom: 12px; }}
            .summary-box {{
                background-color: #f8fafc;
                padding: 20px;
                border-radius: 8px;
                border-left: 4px solid #3b82f6;
                color: #334155;
                font-size: 15px;
                line-height: 1.6;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin-top: 15px;
            }}
            th, td {{
                padding: 12px 15px;
                text-align: left;
                border-bottom: 1px solid #e2e8f0;
            }}
            th {{ background-color: #f1f5f9; color: #475569; font-weight: 600; font-size: 14px; }}
            td {{ color: #0f172a; font-size: 15px; }}
            .mismatch-box {{
                background-color: #fef2f2;
                border: 1px solid #fca5a5;
                border-radius: 8px;
                padding: 15px 20px;
                color: #991b1b;
            }}
            .mismatch-box.perfect {{ background-color: #f0fdf4; border-color: #86efac; color: #166534; }}
            .download-btn {{
                display: inline-block;
                background-color: #2563eb;
                color: #ffffff;
                text-decoration: none;
                font-weight: 500;
                padding: 12px 24px;
                border-radius: 6px;
                margin-top: 20px;
                transition: background-color 0.2s;
            }}
            .download-btn:hover {{ background-color: #1d4ed8; }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header-row">
                <div>
                    <h1>Procurement 3-Way Match Report</h1>
                    <div class="run-id">Run ID: {record_id}</div>
                </div>
                <div class="badge">{status}</div>
            </div>
            
            <div class="section">
                <h2>Executive Summary</h2>
                <div class="summary-box">{summary}</div>
            </div>
            
            <div class="section">
                <h2>Line Item & Total Comparison</h2>
                <table>
                    <thead>
                        <tr>
                            <th>Data Point</th>
                            <th>Purchase Order</th>
                            <th>Invoice</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr>
                            <td><strong>Vendor Name</strong></td>
                            <td>{po_vend}</td>
                            <td>{inv_vend}</td>
                        </tr>
                        <tr>
                            <td><strong>Total Amount</strong></td>
                            <td>${po_tot}</td>
                            <td>${inv_tot}</td>
                        </tr>
                    </tbody>
                </table>
            </div>
            
            <div class="section">
                <h2>Mismatch Reasons</h2>
                <div class="mismatch-box {'perfect' if status == 'APPROVED' else ''}">
                    {mismatch_html}
                </div>
            </div>
            
            <a href="/report/{record_id}" target="_blank" class="download-btn">
                Download Word Report (.docx)
            </a>
        </div>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
