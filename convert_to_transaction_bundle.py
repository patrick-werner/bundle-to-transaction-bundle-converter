#!/usr/bin/env python3
"""
Converts FHIR Bundles to Transaction Bundles.
By default, resources are persisted with PUT update requests within the transaction.
Optionally, POST create requests can be used.
"""

import json
import os
import argparse
import time
from pathlib import Path
from typing import Dict, Any, Optional, List

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False


def add_tag_to_resource(resource: Dict[str, Any], tag_values: List[str]) -> None:
    """
    Adds tags to a FHIR resource.
    
    Args:
        resource: The FHIR resource
        tag_values: List of tag values in format 'system|code|display' or 'system|code'
    """
    if "meta" not in resource:
        resource["meta"] = {}
    
    if "tag" not in resource["meta"]:
        resource["meta"]["tag"] = []
    
    for tag_value in tag_values:
        parts = tag_value.split('|')
        tag = {}
        
        if len(parts) >= 2:
            tag["system"] = parts[0]
            tag["code"] = parts[1]
            if len(parts) >= 3:
                tag["display"] = parts[2]
        else:
            # If no system specified, use simple tag
            tag["code"] = parts[0]
        
        resource["meta"]["tag"].append(tag)


def clean_empty_references(obj: Any) -> None:
    """
    TEMPORARY FIX: Recursively removes reference fields with empty values (e.g., "urn:uuid:")
    TODO: Remove this function when source data is fixed
    
    Args:
        obj: The object to clean (dict, list, or primitive)
    """
    if isinstance(obj, dict):
        keys_to_remove = []
        for key, value in obj.items():
            if key == "reference" and isinstance(value, str) and value.strip() in ["urn:uuid:", ""]:
                keys_to_remove.append(key)
            else:
                clean_empty_references(value)
        
        for key in keys_to_remove:
            del obj[key]
    
    elif isinstance(obj, list):
        for item in obj:
            clean_empty_references(item)


def validate_and_clean_references(bundle: Dict[str, Any]) -> int:
    """
    Validates references within a bundle and removes unresolvable ones.
    Returns the number of invalid references removed.
    
    Args:
        bundle: The FHIR bundle to validate
        
    Returns:
        Number of invalid references removed
    """
    # Collect all valid resource IDs (fullUrl values)
    valid_ids = set()
    if "entry" in bundle:
        for entry in bundle["entry"]:
            if "fullUrl" in entry:
                valid_ids.add(entry["fullUrl"])
            if "resource" in entry and "id" in entry["resource"]:
                # Also add resource ID format
                resource_type = entry["resource"].get("resourceType", "")
                resource_id = entry["resource"]["id"]
                valid_ids.add(f"{resource_type}/{resource_id}")
    
    invalid_count = 0
    invalid_references = []
    
    def clean_references_recursive(obj: Any, path: str = "") -> None:
        nonlocal invalid_count
        
        if isinstance(obj, dict):
            keys_to_remove = []
            for key, value in obj.items():
                current_path = f"{path}.{key}" if path else key
                
                if key == "reference" and isinstance(value, str):
                    # Check if reference is valid
                    if value.startswith("urn:uuid:") or value.startswith("http"):
                        if value not in valid_ids:
                            # Check if it's a relative reference that needs resource type
                            is_valid = False
                            for valid_id in valid_ids:
                                if valid_id.endswith(value) or value in valid_id:
                                    is_valid = True
                                    break
                            
                            if not is_valid:
                                keys_to_remove.append(key)
                                invalid_count += 1
                                invalid_references.append(value)
                else:
                    clean_references_recursive(value, current_path)
            
            for key in keys_to_remove:
                del obj[key]
        
        elif isinstance(obj, list):
            for idx, item in enumerate(obj):
                clean_references_recursive(item, f"{path}[{idx}]")
    
    if "entry" in bundle:
        for entry in bundle["entry"]:
            if "resource" in entry:
                clean_references_recursive(entry["resource"])
    
    return invalid_count, invalid_references


def convert_to_transaction_bundle(
    bundle: Dict[str, Any],
    tags: Optional[List[str]] = None,
    request_method: str = "PUT"
) -> Dict[str, Any]:
    """
    Converts a FHIR Bundle to a Transaction Bundle.
    
    Args:
        bundle: The original bundle
        tags: Optional list of tags to add to each resource
        request_method: FHIR transaction request method ("PUT" or "POST")
        
    Returns:
        The converted Transaction Bundle
    """
    transaction_bundle = {
        "resourceType": "Bundle",
        "type": "transaction",
        "entry": []
    }
    
    # Preserve ID and Meta from original if present
    if "id" in bundle:
        transaction_bundle["id"] = bundle["id"]
    if "meta" in bundle:
        transaction_bundle["meta"] = bundle["meta"]
    if "identifier" in bundle:
        transaction_bundle["identifier"] = bundle["identifier"]
    
    request_method = request_method.upper()
    if request_method not in {"PUT", "POST"}:
        raise ValueError(f"Unsupported request method: {request_method}. Use PUT or POST.")

    # Process all entries
    if "entry" in bundle:
        for entry in bundle["entry"]:
            if "resource" in entry:
                resource = entry["resource"]
                resource_type = resource.get("resourceType")
                resource_id = resource.get("id")

                if not resource_type:
                    raise ValueError("Resource without 'resourceType' found; cannot build transaction request")
                if request_method == "PUT" and not resource_id:
                    raise ValueError(
                        f"Resource of type '{resource_type}' has no 'id'; cannot create PUT update URL"
                    )
                
                # TEMPORARY FIX: Clean empty references (TODO: remove when source data is fixed)
                clean_empty_references(resource)
                
                # Add tags if specified
                if tags:
                    add_tag_to_resource(resource, tags)
                
                # Create new entry for Transaction Bundle
                transaction_entry = {
                    "resource": resource,
                    "request": {
                        "method": request_method,
                        "url": f"{resource_type}/{resource_id}" if request_method == "PUT" else resource_type
                    }
                }
                
                # Preserve fullUrl if present
                if "fullUrl" in entry:
                    transaction_entry["fullUrl"] = entry["fullUrl"]
                
                transaction_bundle["entry"].append(transaction_entry)
    
    return transaction_bundle


def process_bundles(
    input_dir: str,
    output_dir: str,
    tags: Optional[List[str]] = None,
    fhir_server_url: Optional[str] = None,
    request_method: str = "PUT"
):
    """
    Processes all bundles from the input directory and saves
    the Transaction Bundles to the output directory.
    
    Args:
        input_dir: Path to input directory
        output_dir: Path to output directory
        tags: Optional list of tags for all resources
        fhir_server_url: Optional FHIR server URL to POST transaction bundles to
        request_method: FHIR transaction request method ("PUT" or "POST")
    """
    input_path = Path(input_dir)
    output_path = Path(output_dir)
    
    # Check if input directory exists
    if not input_path.exists():
        print(f"Error: Input directory '{input_dir}' does not exist.")
        return
    
    # Create output directory if it doesn't exist
    output_path.mkdir(parents=True, exist_ok=True)
    
    # Check if output directory is not empty
    existing_files = list(output_path.glob("*.json"))
    if existing_files:
        print(f"\nWarning: Output directory '{output_dir}' already contains {len(existing_files)} JSON file(s).")
        response = input("Do you want to clear the directory first? (y/n): ").strip().lower()
        
        if response in ['y', 'yes', 'j', 'ja']:
            for file in existing_files:
                try:
                    file.unlink()
                    print(f"  Deleted: {file.name}")
                except Exception as e:
                    print(f"  Error deleting {file.name}: {str(e)}")
            print(f"✓ Deleted {len(existing_files)} file(s).\n")
        else:
            print("Existing files will be overwritten if filenames match.\n")
    
    # Find all JSON files in input directory
    json_files = list(input_path.glob("*.json"))
    
    if not json_files:
        print(f"No JSON files found in '{input_dir}'.")
        return
    
    print(f"Processing {len(json_files)} bundle(s)...\n")
    
    success_count = 0
    error_count = 0
    skipped_count = 0
    post_success_count = 0
    post_error_count = 0
    
    for json_file in json_files:
        try:
            # Read bundle
            with open(json_file, 'r', encoding='utf-8') as f:
                bundle = json.load(f)

            # Skip non-Bundle JSON files
            if not isinstance(bundle, dict):
                print(f"⚠ {json_file.name}: Skipped (JSON root is not an object)")
                skipped_count += 1
                continue

            if bundle.get("resourceType") != "Bundle":
                actual_type = bundle.get("resourceType", "missing")
                print(f"⚠ {json_file.name}: Skipped (resourceType is '{actual_type}', expected 'Bundle')")
                skipped_count += 1
                continue
            
            # Validate and clean unresolvable references
            invalid_refs, invalid_ref_list = validate_and_clean_references(bundle)
            if invalid_refs > 0:
                print(f"⚠ {json_file.name}: Removed {invalid_refs} unresolvable reference(s)")
                for ref in invalid_ref_list:
                    print(f"    - {ref}")
            
            # Convert to Transaction Bundle
            transaction_bundle = convert_to_transaction_bundle(bundle, tags, request_method)
            
            # Create output file
            output_file = output_path / json_file.name
            
            # Save Transaction Bundle
            with open(output_file, 'w', encoding='utf-8') as f:
                json.dump(transaction_bundle, f, indent=2, ensure_ascii=False)
            
            print(f"✓ {json_file.name} → {output_file.name}")
            success_count += 1
            
            # POST to FHIR server if URL is provided
            if fhir_server_url:
                if not REQUESTS_AVAILABLE:
                    print(f"  ✗ Cannot POST to FHIR server: 'requests' library not installed")
                    print(f"    Install with: pip3 install requests")
                    post_error_count += 1
                else:
                    try:
                        # Ensure URL doesn't end with slash
                        server_url = fhir_server_url.rstrip('/')
                        
                        # POST the transaction bundle
                        response = requests.post(
                            server_url,
                            json=transaction_bundle,
                            headers={
                                'Content-Type': 'application/fhir+json',
                                'Accept': 'application/fhir+json'
                            },
                            timeout=30
                        )
                        
                        if response.status_code in [200, 201]:
                            print(f"  ✓ Posted to FHIR server (HTTP {response.status_code})")
                            post_success_count += 1
                            
                            # Parse and display Patient location from server response
                            try:
                                response_data = response.json()
                                if response_data.get('resourceType') == 'Bundle' and 'entry' in response_data:
                                    # Find the Patient resource in the response
                                    # The order in response matches the order in request
                                    for idx, entry in enumerate(response_data['entry']):
                                        if 'response' in entry and 'location' in entry['response']:
                                            location = entry['response']['location']
                                            # Check if this corresponds to a Patient resource
                                            if 'Patient/' in location:
                                                # Also check the original request to confirm it's a Patient
                                                if idx < len(transaction_bundle.get('entry', [])):
                                                    req_entry = transaction_bundle['entry'][idx]
                                                    if req_entry.get('resource', {}).get('resourceType') == 'Patient':
                                                        print(f"    Patient: {location}")
                                                        break
                            except Exception as e:
                                pass  # Silently ignore parsing errors
                        else:
                            print(f"  ✗ FHIR server error: HTTP {response.status_code}")
                            if response.text:
                                print(f"    {response.text[:500]}")
                            post_error_count += 1
                            
                    except requests.exceptions.RequestException as e:
                        print(f"  ✗ Network error posting to FHIR server: {str(e)}")
                        post_error_count += 1
                    
                    # Wait 1 second between POST requests to avoid overwhelming the server
                    time.sleep(1)
            
        except Exception as e:
            print(f"✗ Error processing {json_file.name}: {str(e)}")
            error_count += 1
    
    print(f"\n{'='*60}")
    print(f"Processing completed:")
    print(f"  Successful: {success_count}")
    print(f"  Skipped:    {skipped_count}")
    print(f"  Errors:     {error_count}")
    print(f"  Output:     {output_path.absolute()}")
    if fhir_server_url:
        print(f"\nFHIR Server Posts:")
        print(f"  Successful: {post_success_count}")
        print(f"  Errors:     {post_error_count}")
    print(f"{'='*60}")


def main():
    parser = argparse.ArgumentParser(
        description="Convert FHIR Bundles to Transaction Bundles",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s --input-dir my-bundles --output-dir my-transactions
  %(prog)s -i bundles -o transaction-bundles
  %(prog)s --tag "http://example.org/tags|processed|Processed"
  %(prog)s -t "http://example.org|import" -t "http://example.org|verified"
  %(prog)s --fhir-server https://fhir.example.com
  %(prog)s -i bundles -s https://fhir.example.com -t "http://example.org|import"
  %(prog)s --request-method POST
        """
    )
    
    parser.add_argument(
        '-i', '--input-dir',
        default='bundles',
        help='Input directory containing the bundles (default: bundles)'
    )
    
    parser.add_argument(
        '-o', '--output-dir',
        default='transaction-bundles',
        help='Output directory for transaction bundles (default: transaction-bundles)'
    )
    
    parser.add_argument(
        '-t', '--tag',
        action='append',
        dest='tags',
        help='Tag for all resources in format "system|code|display" or "system|code" (can be specified multiple times)'
    )
    
    parser.add_argument(
        '-s', '--fhir-server',
        dest='fhir_server_url',
        help='FHIR server URL to POST transaction bundles to (e.g., https://fhir.example.com)'
    )

    parser.add_argument(
        '-m', '--request-method',
        default='PUT',
        choices=['PUT', 'POST', 'put', 'post'],
        help='Transaction request method for bundle entries: PUT (default) or POST'
    )
    
    args = parser.parse_args()
    
    process_bundles(
        args.input_dir,
        args.output_dir,
        args.tags,
        args.fhir_server_url,
        args.request_method.upper()
    )


if __name__ == "__main__":
    main()
