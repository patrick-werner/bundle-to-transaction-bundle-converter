# FHIR Bundle to Transaction Bundle Converter

A Python script to convert FHIR Bundles into Transaction Bundles. By default, resources are configured with PUT update requests; optionally, POST create requests can be used.

## How It Works

The script:
- Reads all JSON files from an input directory
- Converts each bundle to a Transaction Bundle
- Changes the bundle type to `"transaction"`
- Adds a `request` block to each entry (`PUT` by default, optional `POST`)
- Validates all internal references and removes unresolvable ones (with warnings)
- Cleans empty reference fields (temporary fix)
- Preserves original metadata (ID, Meta, Identifier)
- Saves the converted bundles to the output directory
- Optionally POSTs bundles to a FHIR server

## Requirements

- Python 3.6 or higher
- `requests` library (optional, only needed for FHIR server POST functionality)

## Installation

```bash
# Clone repository or download script
git clone <repository-url>
cd bundle-to-transaction-bundle-converter

# Create virtual environment (for macOS with Homebrew Python)
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies (optional, only if you want to POST to FHIR server)
pip install requests

# Optional: Make executable
chmod +x convert_to_transaction_bundle.py
```

## Usage

**Note for macOS users:** If you installed the `requests` library in a virtual environment, activate it first:
```bash
source .venv/bin/activate
```

### Standard Usage

```bash
python3 convert_to_transaction_bundle.py
```

Reads bundles from the `bundles/` directory and writes Transaction Bundles to `transaction-bundles/`.

### With Custom Directories

```bash
python3 convert_to_transaction_bundle.py --input-dir my-bundles --output-dir my-transactions
```

Or short:

```bash
python3 convert_to_transaction_bundle.py -i bundles -o transaction-bundles

# Optional: use POST instead of default PUT
python3 convert_to_transaction_bundle.py --request-method POST
```

### Parameters

| Parameter | Short | Default | Description |
|-----------|-------|---------|-------------|
| `--input-dir` | `-i` | `bundles` | Directory containing input bundles |
| `--output-dir` | `-o` | `transaction-bundles` | Directory for output bundles |
| `--tag` | `-t` | - | Tag for all resources (can be specified multiple times) |
| `--request-method` | `-m` | `PUT` | Entry request method: `PUT` (update) or `POST` (create) |
| `--fhir-server` | `-s` | - | FHIR server URL to POST transaction bundles to |
| `--help` | `-h` | - | Show help |

### Posting to FHIR Server

You can optionally POST the transaction bundles directly to a FHIR server:

```bash
# POST to FHIR server
python3 convert_to_transaction_bundle.py --fhir-server https://fhir.example.com

# With custom directories and tags
python3 convert_to_transaction_bundle.py -i bundles -s https://fhir.example.com -t "http://example.org|import"
```

The script will:
- Convert and save all bundles locally
- POST each transaction bundle to the FHIR server
- Report success/failure for each POST operation
- Use proper FHIR content headers (`application/fhir+json`)

### Adding Tags

Tags can be specified in format `"system|code|display"` or `"system|code"`:

```bash
# Single tag
python3 convert_to_transaction_bundle.py --tag "http://example.org/tags|processed|Processed"

# Multiple tags
python3 convert_to_transaction_bundle.py -t "http://example.org|import" -t "http://example.org|verified"

# Tag without system (code only)
python3 convert_to_transaction_bundle.py -t "processed"
```

## Example

### Before (Original Bundle)

```json
{
  "resourceType": "Bundle",
  "id": "example-bundle",
  "type": "collection",
  "entry": [
    {
      "fullUrl": "urn:uuid:patient-123",
      "resource": {
        "resourceType": "Patient",
        "id": "patient-123",
        "name": [{"family": "Mustermann"}]
      }
    }
  ]
}
```

### After (Transaction Bundle)

```json
{
  "resourceType": "Bundle",
  "id": "example-bundle",
  "type": "transaction",
  "entry": [
    {
      "fullUrl": "urn:uuid:patient-123",
      "resource": {
        "resourceType": "Patient",
        "id": "patient-123",
        "name": [{"family": "Mustermann"}]
      },
      "request": {
        "method": "PUT",
        "url": "Patient/patient-123"
      }
    }
  ]
}
```

## Output

The script provides detailed information about the conversion process:

```
Processing 39 bundle(s)...

⚠ Bundle-example-1.json: Removed 2 unresolvable reference(s)
✓ Bundle-1ccf8ffe-65af-437b-a31f-6fe47d0cee7c.json → Bundle-1ccf8ffe-65af-437b-a31f-6fe47d0cee7c.json
  ✓ Posted to FHIR server (HTTP 200)
    Patient ID: 1
✓ Bundle-05f7b92b-4ca2-429d-a4c0-9eabbd73c48f.json → Bundle-05f7b92b-4ca2-429d-a4c0-9eabbd73c48f.json
  ✓ Posted to FHIR server (HTTP 200)
    Patient ID: 2
...

============================================================
Processing completed:
  Successful: 39
  Errors:     0
  Output:     /path/to/transaction-bundles

FHIR Server Posts:
  Successful: 39
  Errors:     0
============================================================
```

## Error Handling

- If the input directory doesn't exist, an error message is displayed
- Malformed JSON files are skipped and listed in the summary
- JSON files that are not FHIR Bundles (`resourceType != "Bundle"`) are skipped with a warning
- The output directory is created automatically if it doesn't exist
- If the output directory already contains files, you'll be prompted to clear it first
- Unresolvable internal references (e.g., to missing Goals or duplicate IDs) are automatically removed with warnings
- Empty reference fields are cleaned automatically

## Transaction Request Structure

Each resource receives a `request` block with:
- `method`: Configurable via `--request-method` (`PUT` default, optional `POST`)
- `url` for `PUT`: `"<ResourceType>/<id>"` (e.g., `"Patient/patient-123"`)
- `url` for `POST`: `"<ResourceType>"` (e.g., `"Patient"`)

This follows the FHIR standard for Transaction Bundles.  
Note: For `PUT`, every resource must have an `id`.

## License

This project is licensed under the Apache License, Version 2.0. See the `LICENSE` file for details.

## Author

Patrick Werner
