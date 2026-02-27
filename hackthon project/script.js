document.addEventListener('DOMContentLoaded', () => {
    // State variables
    let uploadedFiles = [];
    let isLoading = false;
    let errorMessage = '';
    let resultData = null;

    // API Configuration
    // In a deployed environment, this could be injected via templating (e.g. {{ BACKEND_URL }}) or window config.
    const API_BASE_URL = window.BACKEND_URL || ((window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1') ? 'http://127.0.0.1:8000' : 'http://127.0.0.1:8000');

    // DOM Elements
    const dropZone = document.getElementById('drop-zone');
    const fileInput = document.getElementById('file-input');
    const browseBtn = document.getElementById('browse-btn');
    const fileListContainer = document.getElementById('file-list-container');
    const fileList = document.getElementById('file-list');
    const fileCountLabel = document.getElementById('file-count-label');
    const runMatchBtn = document.getElementById('run-match-btn');
    const btnText = document.getElementById('btn-text');
    const loadingSpinner = document.getElementById('loading-spinner');
    const errorContainer = document.getElementById('error-message');

    if (!dropZone) return;

    // Drag and Drop Logic
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, highlight, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, unhighlight, false);
    });

    function highlight() {
        if (isLoading) return;
        dropZone.style.borderColor = '#2563eb';
        dropZone.style.backgroundColor = '#eff6ff';
        const icon = dropZone.querySelector('.upload-icon');
        if (icon) {
            icon.style.color = '#2563eb';
            icon.style.transform = 'translateY(-2px)';
        }
    }

    function unhighlight() {
        dropZone.style.borderColor = '';
        dropZone.style.backgroundColor = '';
        const icon = dropZone.querySelector('.upload-icon');
        if (icon) {
            icon.style.color = '';
            icon.style.transform = '';
        }
    }

    dropZone.addEventListener('drop', handleDrop, false);

    function handleDrop(e) {
        if (isLoading) return;
        let dt = e.dataTransfer;
        let files = dt.files;
        handleFiles(files);
    }

    // Browse Button Logic
    browseBtn.addEventListener('click', () => {
        if (!isLoading) {
            fileInput.click();
        }
    });

    fileInput.addEventListener('change', function () {
        handleFiles(this.files);
        // Reset input so the same files can be selected again if removed
        this.value = '';
    });

    function handleFiles(files) {
        const allowedExtensions = ['.txt', '.docx'];

        Array.from(files).forEach(file => {
            const ext = getExtension(file.name);
            if (allowedExtensions.includes(ext.toLowerCase())) {
                // Check if file already exists
                if (!uploadedFiles.some(f => f.name === file.name)) {
                    uploadedFiles.push(file);
                }
            } else {
                showError(`File type not supported: ${file.name}. Only .txt and .docx allowed.`);
            }
        });

        updateUI();
    }

    function getExtension(filename) {
        return filename.slice((Math.max(0, filename.lastIndexOf(".")) || Infinity));
    }

    function removeFile(index) {
        if (isLoading) return;
        uploadedFiles.splice(index, 1);
        hideError();
        updateUI();
    }

    function updateUI() {
        // Update file list visibility
        if (uploadedFiles.length > 0) {
            fileListContainer.classList.remove('hidden');
            fileCountLabel.textContent = `Selected files: ${uploadedFiles.length}`;

            // Render files
            fileList.innerHTML = '';
            uploadedFiles.forEach((file, index) => {
                const li = document.createElement('li');
                li.className = 'file-item';
                li.innerHTML = `
                    <span class="file-item-name" title="${file.name}">${file.name}</span>
                    <button class="remove-file" data-index="${index}" title="Remove file">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <line x1="18" y1="6" x2="6" y2="18"></line>
                            <line x1="6" y1="6" x2="18" y2="18"></line>
                        </svg>
                    </button>
                `;
                fileList.appendChild(li);
            });

            // Add remove event listeners
            document.querySelectorAll('.remove-file').forEach(btn => {
                btn.addEventListener('click', (e) => {
                    const index = parseInt(e.currentTarget.getAttribute('data-index'));
                    removeFile(index);
                });
            });

            // Enable run match btn
            runMatchBtn.disabled = false;
        } else {
            fileListContainer.classList.add('hidden');
            runMatchBtn.disabled = true;
        }
    }

    function showError(msg) {
        errorMessage = msg;
        const textElement = document.getElementById('error-text');
        if (textElement) {
            textElement.textContent = msg;
        }
        errorContainer.classList.remove('hidden');
    }

    function hideError() {
        errorMessage = '';
        errorContainer.classList.add('hidden');
    }

    function setLoading(loading) {
        isLoading = loading;
        if (loading) {
            runMatchBtn.disabled = true;
            btnText.textContent = 'Processing...';
            loadingSpinner.classList.remove('hidden');
            browseBtn.disabled = true;
            fileInput.disabled = true;
            // Disable remove buttons
            document.querySelectorAll('.remove-file').forEach(btn => {
                btn.disabled = true;
                btn.style.opacity = '0.5';
                btn.style.cursor = 'not-allowed';
            });
        } else {
            runMatchBtn.disabled = uploadedFiles.length === 0;
            btnText.textContent = 'Run 3-Way Match';
            loadingSpinner.classList.add('hidden');
            browseBtn.disabled = false;
            fileInput.disabled = false;
            // Enable remove buttons
            document.querySelectorAll('.remove-file').forEach(btn => {
                btn.disabled = false;
                btn.style.opacity = '';
                btn.style.cursor = 'pointer';
            });
        }
    }

    // Run Match Action
    runMatchBtn.addEventListener('click', async () => {
        if (uploadedFiles.length === 0 || isLoading) return;

        hideError();
        setLoading(true);

        // Prepare form data
        const formData = new FormData();
        uploadedFiles.forEach(file => {
            formData.append('files', file);
        });

        // Append settings attributes
        formData.append('api_key', localStorage.getItem('groqApiKey') || '');
        formData.append('strictness', localStorage.getItem('matchingStrictness') || 'exact');

        try {
            // Health check before upload
            try {
                const healthRes = await fetch(`${API_BASE_URL}/health`);
                if (!healthRes.ok) {
                    let err = new Error();
                    err.code = "ERR_NETWORK";
                    throw err;
                }
            } catch (err) {
                let networkErr = new Error();
                networkErr.code = "ERR_NETWORK";
                throw networkErr;
            }

            // Call the backend API
            let response;
            try {
                response = await fetch(`${API_BASE_URL}/upload`, {
                    method: 'POST',
                    body: formData
                });
            } catch (err) {
                let networkErr = new Error();
                networkErr.code = "ERR_NETWORK";
                throw networkErr;
            }

            if (!response.ok) {
                let errorMsg = `Server error: ${response.status} ${response.statusText}`;
                try {
                    const errorJson = await response.json();
                    if (errorJson.detail) {
                        errorMsg = typeof errorJson.detail === 'string' ? errorJson.detail : JSON.stringify(errorJson.detail);
                    }
                } catch (e) {
                    // Ignore JSON parsing errors for error responses
                }
                let err = new Error();
                err.response = errorMsg;
                throw err;
            }

            const data = await response.json();

            const runId = data.record_id || 'UNKNOWN';
            const reportUrl = `${API_BASE_URL}/report-view/${runId}`;

            // Redirect user to the report in a new tab
            window.open(reportUrl, '_blank');

            // Show the View Full Report button
            const viewReportBtn = document.getElementById('view-report-btn');
            if (viewReportBtn) {
                viewReportBtn.onclick = () => window.open(reportUrl, '_blank');
                viewReportBtn.classList.remove('hidden');
            }
        } catch (error) {
            console.error('API Error:', error);

            let displayMsg;
            if (error.code === "ERR_NETWORK") {
                displayMsg = "Backend not running. Please start FastAPI server on port 8000.";
            } else if (error.response) {
                displayMsg = error.response;
            } else {
                displayMsg = "Unexpected error occurred. Check console logs.";
            }

            showError(displayMsg);
        } finally {
            setLoading(false);
        }
    });

    // Settings Logic
    const settingsBtn = document.getElementById('settings-btn');
    const settingsModal = document.getElementById('settings-modal');
    const closeSettingsBtn = document.getElementById('close-settings-btn');
    const saveSettingsBtn = document.getElementById('save-settings-btn');
    const apiKeyInput = document.getElementById('api-key-input');
    const strictnessSelect = document.getElementById('strictness-select');

    const loadSettings = () => {
        if (apiKeyInput) apiKeyInput.value = localStorage.getItem('groqApiKey') || '';
        if (strictnessSelect) strictnessSelect.value = localStorage.getItem('matchingStrictness') || 'exact';
    };

    const saveSettings = () => {
        if (apiKeyInput) localStorage.setItem('groqApiKey', apiKeyInput.value.trim());
        if (strictnessSelect) localStorage.setItem('matchingStrictness', strictnessSelect.value);
        if (settingsModal) settingsModal.classList.add('hidden');
    };

    if (settingsBtn) {
        settingsBtn.addEventListener('click', () => {
            loadSettings();
            if (settingsModal) settingsModal.classList.remove('hidden');
        });
    }

    if (closeSettingsBtn) {
        closeSettingsBtn.addEventListener('click', () => {
            if (settingsModal) settingsModal.classList.add('hidden');
        });
    }

    if (settingsModal) {
        settingsModal.addEventListener('click', (e) => {
            if (e.target === settingsModal) {
                settingsModal.classList.add('hidden');
            }
        });
    }

    if (saveSettingsBtn) {
        saveSettingsBtn.addEventListener('click', saveSettings);
    }
});

