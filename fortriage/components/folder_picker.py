"""Directory-selection custom component for mechanism (c) of file staging.

Streamlit's ``st.file_uploader`` has no directory-picker mode. This module
wraps a native ``<input type="file" webkitdirectory multiple>`` element
inside ``st.components.v1.html``, using the standard unidirectional
``Streamlit.setComponentValue()`` bridge (implemented here directly via the
underlying ``postMessage`` protocol) to send back a list of
``{name, data_base64}`` records, decoded into :class:`StagedFile` on the
Python side. No third-party package is required — this is built entirely
on ``streamlit.components.v1``, already part of Streamlit.
"""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit.components.v1 as components

from fortriage.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_MB
from fortriage.uploads import StagedFile

_COMPONENT_HTML: str = """
<input type="file" id="folder-input" webkitdirectory multiple
       style="font-family: sans-serif; font-size: 0.9rem;" />
<script>
const input = document.getElementById("folder-input");

function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => {
            const result = reader.result;
            const base64 = result.substring(result.indexOf(",") + 1);
            resolve({ name: file.name, data_base64: base64 });
        };
        reader.onerror = reject;
        reader.readAsDataURL(file);
    });
}

input.addEventListener("change", async (event) => {
    const files = Array.from(event.target.files);
    const records = await Promise.all(files.map(readFileAsBase64));
    window.parent.postMessage(
        { type: "streamlit:setComponentValue", value: records },
        "*"
    );
});
</script>
"""
"""HTML/JS injected via ``st.components.v1.html``. Reads every selected file
as base64 through ``FileReader`` and posts the resulting records back to
Streamlit via the standard ``postMessage``-based ``setComponentValue``
bridge."""


def render() -> list[StagedFile]:
    """Render the folder-picker control and return the selected files.

    Client-side filtering is not trusted: every returned record is
    re-validated in Python against :data:`ALLOWED_EXTENSIONS` and
    :data:`MAX_FILE_SIZE_MB` before being included in the result, since
    this upload path bypasses the native ``st.file_uploader`` cap entirely.

    :returns: The currently selected files that pass validation, as
        :class:`StagedFile` instances. Returns an empty list when nothing
        has been selected yet.
    """
    component_value = components.html(_COMPONENT_HTML, height=100)

    if not component_value:
        return []

    max_size_bytes = MAX_FILE_SIZE_MB * 1024 * 1024
    staged: list[StagedFile] = []

    for record in component_value:
        name = record["name"]
        data = base64.b64decode(record["data_base64"])

        extension = Path(name).suffix.lower()
        if extension not in ALLOWED_EXTENSIONS:
            continue

        if len(data) > max_size_bytes:
            continue

        staged.append(StagedFile(name=name, data=data))

    return staged
