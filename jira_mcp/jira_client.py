"""
Jira Client Module

HTTP client for Jira Cloud REST API using Basic Auth.
"""

import base64
import re
from typing import Any, Optional
from urllib.parse import urlsplit

import requests

from jira_mcp.field_mappings import map_custom_fields, reverse_map_fields


class JiraHTTPError(requests.HTTPError):
    """HTTPError whose message carries Jira's error body. Still a requests.HTTPError for existing callers."""


def describe_error(response: requests.Response) -> str:
    """'Jira HTTP 403 Forbidden on DELETE /rest/api/3/issue/X; errorMessages=[...]; errors={...}; request_id=...'"""
    req = getattr(response, "request", None)
    method = getattr(req, "method", None) or ""
    path = urlsplit(getattr(req, "url", None) or response.url or "").path
    head = f"Jira HTTP {response.status_code} {response.reason or ''}".rstrip()
    parts = [f"{head} on {method} {path}".rstrip()]
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        if body.get("errorMessages"):
            parts.append(f"errorMessages={body['errorMessages']}")
        if body.get("errors"):
            parts.append(f"errors={body['errors']}")
        if body.get("message"):
            parts.append(f"message={body['message']}")
    elif response.text:
        parts.append(f"body={response.text[:300]}")
    rid = response.headers.get("x-arequestid")
    if rid:
        parts.append(f"request_id={rid}")
    return "; ".join(parts)


def with_detail(response: requests.Response) -> requests.Response:
    """Make response.raise_for_status() raise JiraHTTPError with describe_error() as the message."""
    def raise_for_status() -> None:
        if response.status_code >= 400:
            raise JiraHTTPError(describe_error(response), response=response)
    response.raise_for_status = raise_for_status
    return response


class JiraFieldError(ValueError):
    """A 400 from create/update. .errors = Jira's {field id: message} (the server adds allowed values)."""

    def __init__(self, message: str, errors: Optional[dict[str, Any]] = None) -> None:
        super().__init__(message)
        self.errors = errors or {}


_SEARCH_BASE = {"key", "summary", "status", "assignee", "created", "updated"}
# Time tracking as Jira returns it: timetracking = {originalEstimate, remainingEstimate, timeSpent} as text
# plus *Seconds; {} = nothing set. Aggregates (seconds, this issue + sub-tasks) are null when nothing is set.
TIME_FIELDS = ("timetracking", "aggregatetimeoriginalestimate", "aggregatetimespent")


class JiraClient:
    """HTTP client for Jira Cloud REST API."""

    def __init__(self, base_url: str, email: str, api_token: str) -> None:
        """
        Initialize the Jira client.

        Args:
            base_url: Jira instance URL (e.g., https://company.atlassian.net)
            email: User email for authentication
            api_token: Jira API token
        """
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.api_token = api_token

        # Create Basic Auth header
        credentials = f"{email}:{api_token}"
        encoded = base64.b64encode(credentials.encode()).decode()
        self.auth_header = f"Basic {encoded}"

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[dict[str, Any]] = None,
        json_data: Optional[dict[str, Any]] = None,
    ) -> requests.Response:
        """
        Make an authenticated request to the Jira API.

        Args:
            method: HTTP method (GET, POST, PUT, DELETE)
            endpoint: API endpoint (e.g., /rest/api/3/myself)
            params: Optional query parameters
            json_data: Optional JSON body data

        Returns:
            requests.Response object
        """
        url = f"{self.base_url}{endpoint}"

        headers = {
            "Authorization": self.auth_header,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

        response = requests.request(
            method=method,
            url=url,
            headers=headers,
            params=params,
            json=json_data,
            timeout=30,
        )

        return with_detail(response)

    def _all_fields(self, refresh: bool = False) -> list[dict[str, Any]]:
        """GET /field, cached per client (refresh=True refetches, e.g. after a field was created)."""
        if refresh or getattr(self, "_field_list", None) is None:
            r = self._request("GET", "/rest/api/3/field")
            r.raise_for_status()
            self._field_list = r.json()
        return self._field_list

    def _field_id(self, f: str) -> str:
        """A field id passes through; a field name ("Billing", any case) resolves to its id via /field (cached; an
        unknown name refetches once)."""
        if f.startswith(("*", "-")) or re.fullmatch(r"customfield_\d+|[a-z][a-zA-Z0-9]*", f):
            return f
        ids: list[str] = []
        for refresh in (False, True):
            ids = [d["id"] for d in self._all_fields(refresh) if str(d.get("name", "")).casefold() == f.casefold()]
            if ids:
                break
        if not ids:
            raise ValueError(f"unknown field '{f}': pass a field id or its exact name (list_fields)")
        if len(ids) > 1:
            raise ValueError(f"field name '{f}' is ambiguous: {', '.join(sorted(ids))}; pass the id")
        return ids[0]

    def search_issues(
        self,
        jql: str,
        max_results: int = 50,
        fields: Optional[list[str]] = None,
        next_page_token: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Search issues using JQL.

        Args:
            jql: JQL query string
            max_results: Max results to return (default 50, max 100)
            fields: Fields to return (default: key, summary, status, assignee, created, updated)
            next_page_token: token from a previous call's next_page_token (paging)

        Returns:
            {
                'total': int,  (issues on this page)
                'next_page_token': str | None,  (None on the last page)
                'issues': [
                    {
                        'key': str,
                        'summary': str,
                        'status': str,
                        'assignee': str (optional),
                        'created': str,
                        'updated': str
                    }
                ]
            }
        """
        if fields is None:
            fields = ["key", "summary", "status", "assignee", "created", "updated"]
        asked = list(fields)
        fields = [self._field_id(f) for f in asked]  # names ("Billing") -> ids; ids pass through
        out_key = dict(zip(fields, asked))

        # Cap max_results at 100
        if max_results > 100:
            max_results = 100

        params = {
            "jql": jql,
            "maxResults": max_results,
            "fields": ",".join(fields),
        }
        if next_page_token:
            params["nextPageToken"] = next_page_token

        response = self._request("GET", "/rest/api/3/search/jql", params=params)

        if response.status_code == 400:
            error_data = response.json()
            raise ValueError(f"Invalid JQL: {error_data.get('errorMessages', [])}")

        response.raise_for_status()

        data = response.json()

        # Transform to cleaner format
        issues = []
        # Requested fields beyond the summary set come back raw under their id (e.g. timetracking,
        # aggregatetimeoriginalestimate); before this they were requested from Jira and dropped here.
        extra = [f for f in fields if f not in _SEARCH_BASE and not f.startswith(("*", "-"))]
        for issue in data.get("issues", []):
            fields_data = issue.get("fields", {})
            transformed = {
                "key": issue.get("key"),
                "summary": fields_data.get("summary"),
                "status": fields_data.get("status", {}).get("name") if fields_data.get("status") else None,
                "created": fields_data.get("created"),
                "updated": fields_data.get("updated"),
            }
            # Add assignee if present
            assignee = fields_data.get("assignee")
            if assignee:
                transformed["assignee"] = assignee.get("displayName")
            for f in extra:
                transformed[out_key.get(f, f)] = fields_data.get(f)

            issues.append(transformed)

        # New API uses pagination tokens instead of total count
        # Return count of returned issues as total when total not available
        token = data.get("nextPageToken")
        if data.get("isLast", token is None):
            token = None
        return {
            "total": data.get("total", len(issues)),
            "issues": issues,
            "next_page_token": token,
        }

    def get_issue(self, issue_key: str) -> dict[str, Any]:
        """
        Get full issue details.

        Args:
            issue_key: Issue key like "IT-123"

        Returns:
            {
                'key': str,
                'summary': str,
                'description': str,
                'status': {'name': str, 'id': str},
                'issue_type': str,
                'priority': str,
                'assignee': str (optional),
                'reporter': str,
                'created': str,
                'updated': str,
                'resolution': str (optional),
                'labels': list[str],
                'components': list[str]
            }
        """
        response = self._request("GET", f"/rest/api/3/issue/{issue_key}")

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        response.raise_for_status()

        data = response.json()
        fields = data.get("fields", {})

        # Transform to cleaner format
        result = {
            "key": data.get("key"),
            "summary": fields.get("summary"),
            "description": self._extract_description(fields.get("description")),
            "status": {
                "name": fields.get("status", {}).get("name"),
                "id": fields.get("status", {}).get("id"),
            } if fields.get("status") else None,
            "issue_type": fields.get("issuetype", {}).get("name") if fields.get("issuetype") else None,
            "priority": fields.get("priority", {}).get("name") if fields.get("priority") else None,
            "created": fields.get("created"),
            "updated": fields.get("updated"),
            "labels": fields.get("labels", []),
            "components": [c.get("name") for c in fields.get("components", [])],
        }

        # Add optional fields
        assignee = fields.get("assignee")
        if assignee:
            result["assignee"] = assignee.get("displayName")

        reporter = fields.get("reporter")
        if reporter:
            result["reporter"] = reporter.get("displayName")

        resolution = fields.get("resolution")
        if resolution:
            result["resolution"] = resolution.get("name")

        # Time tracking, raw (None = Jira did not return the field, e.g. time tracking off)
        for k in TIME_FIELDS:
            result[k] = fields.get(k)

        # Map custom fields to friendly names
        project_key = fields.get("project", {}).get("key", "")
        custom_field_data = map_custom_fields(project_key, fields)
        result.update(custom_field_data)

        return result

    def _extract_description(self, description: Any) -> Optional[str]:
        """
        Extract plain text from Jira's ADF (Atlassian Document Format) description.

        Handles: paragraph, heading, bulletList, orderedList, codeBlock, blockquote.
        Unknown node types extract text children gracefully.

        Args:
            description: ADF document or None

        Returns:
            Plain text string or None
        """
        if description is None:
            return None

        if isinstance(description, dict) and description.get("type") == "doc":
            lines = self._extract_adf_node(description)
            return "\n".join(lines) if lines else None

        # Fallback for unexpected format
        return str(description) if description else None

    def _extract_adf_node(self, node: dict[str, Any], list_index: int = 0) -> list[str]:
        """Recursively extract text from ADF node."""
        node_type = node.get("type", "")
        content = node.get("content", [])
        lines: list[str] = []

        if node_type == "doc":
            for child in content:
                lines.extend(self._extract_adf_node(child))

        elif node_type == "paragraph":
            text = self._extract_text_content(content)
            if text:
                lines.append(text)

        elif node_type == "heading":
            level = node.get("attrs", {}).get("level", 1)
            text = self._extract_text_content(content)
            if text:
                lines.append(f"{'#' * level} {text}")

        elif node_type == "bulletList":
            for child in content:
                child_lines = self._extract_adf_node(child)
                for line in child_lines:
                    lines.append(f"- {line}")

        elif node_type == "orderedList":
            for i, child in enumerate(content, start=1):
                child_lines = self._extract_adf_node(child)
                for line in child_lines:
                    lines.append(f"{i}. {line}")

        elif node_type == "listItem":
            text = self._extract_text_content(content)
            if text:
                lines.append(text)
            for child in content:
                if child.get("type") not in ("text", "paragraph"):
                    lines.extend(self._extract_adf_node(child))

        elif node_type == "codeBlock":
            text = self._extract_text_content(content)
            lines.append("```")
            if text:
                lines.append(text)
            lines.append("```")

        elif node_type == "blockquote":
            for child in content:
                child_lines = self._extract_adf_node(child)
                for line in child_lines:
                    lines.append(f"> {line}")

        else:
            # Unknown node type: try to extract any text content
            text = self._extract_text_content(content)
            if text:
                lines.append(text)

        return lines

    def _extract_text_content(self, content: list[dict[str, Any]]) -> str:
        """Extract text from a list of inline content nodes."""
        texts = []
        for item in content:
            if item.get("type") == "text":
                texts.append(item.get("text", ""))
            elif item.get("type") == "paragraph":
                texts.append(self._extract_text_content(item.get("content", [])))
        return "".join(texts)

    def _to_adf(self, text: str) -> dict[str, Any]:
        """
        Convert plain text to Atlassian Document Format (ADF).

        Args:
            text: Plain text string

        Returns:
            ADF document dict
        """
        paragraphs = []
        for line in text.split("\n"):
            if line:
                paragraphs.append({
                    "type": "paragraph",
                    "content": [{"type": "text", "text": line}]
                })
            else:
                # Empty line becomes empty paragraph
                paragraphs.append({"type": "paragraph", "content": []})

        return {
            "type": "doc",
            "version": 1,
            "content": paragraphs if paragraphs else [{"type": "paragraph", "content": []}]
        }

    def create_issue(
        self,
        project: str,
        issue_type: str,
        summary: str,
        description: Optional[str] = None,
        priority: Optional[str] = None,
        assignee: Optional[str] = None,
        labels: Optional[list[str]] = None,
        components: Optional[list[str]] = None,
        parent_key: Optional[str] = None,
        epic_link: Optional[str] = None,
        work_type: Optional[str] = None,
        risk_level: Optional[str] = None,
        approvers: Optional[list[dict[str, Any]]] = None,
        affected_systems: Optional[list[str]] = None,
        implementation_window_start: Optional[str] = None,
        implementation_window_end: Optional[str] = None,
        rollback_plan: Optional[str] = None,
        custom_fields: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        Create a new issue.

        Args:
            project: Project key (e.g., "ITPROJ", "ITHELP", "ITCM")
            issue_type: Issue type name ("Epic", "Task", "Sub-task", etc.)
            summary: Issue summary (required)
            description: Issue description (plain text, converted to ADF)
            priority: Priority name ("High", "Medium", "Low")
            assignee: Assignee email or account ID
            labels: List of label names
            components: List of component names
            parent_key: Parent issue key (for subtasks)
            epic_link: Epic issue key (for tasks under an epic)
            work_type: ITHELP/ITCM Work Type (Hardware, Software, Access, Network, Security, Maintenance, Other)
            risk_level: ITCM Risk Level (Low, Medium, High)
            approvers: ITCM Approvers list
            affected_systems: ITCM Affected Systems
            implementation_window_start: ITCM Implementation Window Start (ISO datetime)
            implementation_window_end: ITCM Implementation Window End (ISO datetime)
            rollback_plan: ITCM Rollback Plan (plain text)
            custom_fields: Raw custom field values (escape hatch for unmapped fields)

        Returns:
            {'key': 'ITPROJ-123', 'url': 'https://...'}
        """
        fields: dict[str, Any] = {
            "project": {"key": project},
            "issuetype": {"name": issue_type},
            "summary": summary,
        }

        # Description is required by ITPROJ - default to summary if not provided
        if description:
            fields["description"] = self._to_adf(description)
        else:
            fields["description"] = self._to_adf(summary)

        # No priority given = send none; Jira applies the project's priority-scheme default.
        # (A hardcoded "Medium" failed on projects whose scheme has no Medium, e.g. MDRN ENG: P1-P4.)
        if priority:
            fields["priority"] = {"name": priority}

        if assignee:
            # Try email format first
            fields["assignee"] = {"id": assignee} if "@" not in assignee else {"emailAddress": assignee}

        if labels:
            fields["labels"] = labels

        if components:
            fields["components"] = [{"name": c} for c in components]

        # Parent for subtasks
        if parent_key:
            fields["parent"] = {"key": parent_key}

        # Epic link for tasks (customfield_10014)
        if epic_link:
            fields["customfield_10014"] = epic_link

        # Build friendly fields dict and map to customfield IDs
        friendly_fields: dict[str, Any] = {}
        if work_type:
            friendly_fields['work_type'] = {'value': work_type}
        if risk_level:
            friendly_fields['risk_level'] = {'value': risk_level}
        if approvers:
            friendly_fields['approvers'] = approvers
        if affected_systems:
            friendly_fields['affected_systems'] = affected_systems
        if implementation_window_start:
            friendly_fields['implementation_window_start'] = implementation_window_start
        if implementation_window_end:
            friendly_fields['implementation_window_end'] = implementation_window_end
        if rollback_plan:
            friendly_fields['rollback_plan'] = self._to_adf(rollback_plan)

        # Map friendly names to customfield IDs
        if friendly_fields:
            mapped_fields = reverse_map_fields(project, friendly_fields)
            fields.update(mapped_fields)

        # Add raw custom fields (escape hatch for unmapped fields)
        if custom_fields:
            fields.update(custom_fields)

        payload = {"fields": fields}

        response = self._request("POST", "/rest/api/3/issue", json_data=payload)

        if response.status_code == 400:
            error_data = response.json()
            errors = error_data.get("errors", {})
            error_messages = error_data.get("errorMessages", [])
            raise JiraFieldError(f"Create failed: {errors} {error_messages}", errors)

        if response.status_code == 404:
            raise ValueError(f"Project or issue type not found: {project}/{issue_type}")

        response.raise_for_status()

        data = response.json()
        issue_key = data.get("key")

        return {
            "key": issue_key,
            "url": f"{self.base_url}/browse/{issue_key}",
        }

    def update_issue(
        self,
        issue_key: str,
        fields: dict[str, Any],
        custom_fields: Optional[dict[str, Any]] = None,
        update: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """
        Update issue fields.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-123")
            fields: Fields to update. Supported:
                - summary: str
                - description: str (plain text, converted to ADF)
                - priority: str (e.g., "High")
                - assignee: str (email or account ID)
                - labels: list[str] (replaces existing)
                - components: list[str] (replaces existing)
                - work_type: str (Hardware, Software, etc.)
                - risk_level: str (Low, Medium, High)
                - approvers: list[dict] ([{'accountId': '...'}])
                - affected_systems: list[str]
                - implementation_window_start: str (ISO datetime)
                - implementation_window_end: str (ISO datetime)
                - rollback_plan: str (plain text)
            custom_fields: Raw custom field values (escape hatch for unmapped fields)
            update: REST `update` operations, e.g. {"timetracking": [{"edit": {"originalEstimate": ""}}]}

        Returns:
            {'key': 'ITPROJ-123', 'updated': '2026-02-04T...'}; plus 'timetracking' (read back after
            the write) when the request touched time tracking
        """
        # Extract project key from issue key (e.g., "ITPROJ-123" -> "ITPROJ")
        project = issue_key.rsplit("-", 1)[0]

        update_fields: dict[str, Any] = {}

        if "summary" in fields:
            update_fields["summary"] = fields["summary"]

        if "description" in fields:
            update_fields["description"] = self._to_adf(fields["description"])

        if "priority" in fields:
            update_fields["priority"] = {"name": fields["priority"]}

        if "assignee" in fields:
            assignee = fields["assignee"]
            update_fields["assignee"] = {"id": assignee} if "@" not in assignee else {"emailAddress": assignee}

        if "labels" in fields:
            update_fields["labels"] = fields["labels"]

        if "components" in fields:
            update_fields["components"] = [{"name": c} for c in fields["components"]]

        # Build friendly fields dict for custom field mapping
        friendly_fields: dict[str, Any] = {}
        if "work_type" in fields:
            friendly_fields["work_type"] = {"value": fields["work_type"]}
        if "risk_level" in fields:
            friendly_fields["risk_level"] = {"value": fields["risk_level"]}
        if "approvers" in fields:
            friendly_fields["approvers"] = fields["approvers"]
        if "affected_systems" in fields:
            friendly_fields["affected_systems"] = fields["affected_systems"]
        if "implementation_window_start" in fields:
            friendly_fields["implementation_window_start"] = fields["implementation_window_start"]
        if "implementation_window_end" in fields:
            friendly_fields["implementation_window_end"] = fields["implementation_window_end"]
        if "rollback_plan" in fields:
            friendly_fields["rollback_plan"] = self._to_adf(fields["rollback_plan"])

        # Map friendly names to customfield IDs
        if friendly_fields:
            mapped_fields = reverse_map_fields(project, friendly_fields)
            update_fields.update(mapped_fields)

        # Add raw custom fields (escape hatch for unmapped fields)
        if custom_fields:
            update_fields.update(custom_fields)

        payload: dict[str, Any] = {"fields": update_fields}
        if update:
            payload["update"] = update

        response = self._request("PUT", f"/rest/api/3/issue/{issue_key}", json_data=payload)

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        if response.status_code == 400:
            error_data = response.json()
            raise JiraFieldError(f"Update failed: {error_data}", error_data.get("errors"))

        response.raise_for_status()

        # PUT returns 204 No Content on success - get updated timestamp
        issue = self.get_issue(issue_key)

        out = {
            "key": issue_key,
            "updated": issue.get("updated"),
        }
        if "timetracking" in update_fields or "timetracking" in (update or {}):
            out["timetracking"] = issue.get("timetracking")
        return out

    def add_comment(
        self,
        issue_key: str,
        body: str,
        visibility: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """
        Add a comment to an issue.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-123")
            body: Comment text (plain text, converted to ADF)
            visibility: Optional visibility restriction
                {'type': 'role', 'value': 'Administrators'}

        Returns:
            {'comment_id': '12345', 'created': '2026-02-04T...'}
        """
        payload: dict[str, Any] = {
            "body": self._to_adf(body)
        }

        if visibility:
            payload["visibility"] = visibility

        response = self._request("POST", f"/rest/api/3/issue/{issue_key}/comment", json_data=payload)

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        if response.status_code == 400:
            error_data = response.json()
            raise ValueError(f"Comment failed: {error_data}")

        response.raise_for_status()

        data = response.json()

        return {
            "comment_id": data.get("id"),
            "created": data.get("created"),
        }

    def get_transitions(self, issue_key: str) -> list[dict[str, Any]]:
        """
        Get available transitions for an issue.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-45")

        Returns:
            [
                {'id': '2', 'name': 'To Do'},
                {'id': '3', 'name': 'In Progress'},
                ...
            ]
        """
        response = self._request("GET", f"/rest/api/3/issue/{issue_key}/transitions")

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        response.raise_for_status()

        data = response.json()
        transitions = data.get("transitions", [])

        return [
            {"id": t["id"], "name": t["name"]}
            for t in transitions
        ]

    def transition_issue(
        self,
        issue_key: str,
        transition_name: str,
    ) -> dict[str, Any]:
        """
        Transition issue through workflow.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-45")
            transition_name: Transition name (case-insensitive), e.g., "In Progress", "Done"

        Returns:
            {
                'key': 'ITPROJ-45',
                'new_status': 'In Progress',
                'transitioned': '2026-02-04T...'
            }

        Raises:
            ValueError: If transition not available (lists valid transitions)
        """
        # Get available transitions
        transitions = self.get_transitions(issue_key)

        if not transitions:
            raise ValueError(f"No transitions available for {issue_key}")

        # Find matching transition (case-insensitive)
        transition_lower = transition_name.lower()
        matches = [t for t in transitions if t["name"].lower() == transition_lower]

        if not matches:
            available = ", ".join(t["name"] for t in transitions)
            raise ValueError(
                f"Transition '{transition_name}' not available for {issue_key}. "
                f"Available: {available}"
            )

        if len(matches) > 1:
            match_names = ", ".join(t["name"] for t in matches)
            raise ValueError(
                f"Multiple transitions match '{transition_name}': {match_names}"
            )

        transition = matches[0]

        # Execute transition
        payload = {"transition": {"id": transition["id"]}}
        response = self._request(
            "POST",
            f"/rest/api/3/issue/{issue_key}/transitions",
            json_data=payload,
        )

        if response.status_code == 400:
            error_data = response.json()
            raise ValueError(f"Transition failed: {error_data}")

        response.raise_for_status()

        # Get updated issue to confirm new status
        issue = self.get_issue(issue_key)

        return {
            "key": issue_key,
            "new_status": issue["status"]["name"],
            "transitioned": issue["updated"],
        }

    def delete_issue(self, issue_key: str) -> dict[str, Any]:
        """
        Delete an issue permanently.

        WARNING: Cannot be undone. Use with caution.
        For cleanup/testing. Consider transition to Done for normal workflow.

        Note: Subtasks must be deleted before parents.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-123")

        Returns:
            {'key': 'ITPROJ-123', 'deleted': True, 'deleted_at': '2026-02-04T...'}
        """
        from datetime import datetime, timezone

        response = self._request("DELETE", f"/rest/api/3/issue/{issue_key}")

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        if response.status_code == 400:
            error_data = response.json()
            raise ValueError(f"Delete failed: {error_data}")

        if response.status_code == 403:
            raise ValueError(f"{describe_error(response)}; hint: the token user needs the 'Delete issues' "
                             f"permission in this project's permission scheme (nothing was deleted)")

        response.raise_for_status()

        return {
            "key": issue_key,
            "deleted": True,
            "deleted_at": datetime.now(timezone.utc).isoformat(),
        }

    def search_users(
        self,
        query: str,
        max_results: int = 50,
    ) -> list[dict[str, Any]]:
        """
        Search for users in Jira instance.

        Args:
            query: Search string (name, email, username)
            max_results: Maximum results to return (default 50)

        Returns:
            List of user dicts with accountId, displayName, emailAddress, active
        """
        params = {
            "query": query,
            "maxResults": max_results,
        }

        response = self._request("GET", "/rest/api/3/user/search", params=params)
        response.raise_for_status()

        data = response.json()

        # Return list of users with relevant fields
        return [
            {
                "accountId": user.get("accountId"),
                "displayName": user.get("displayName"),
                "emailAddress": user.get("emailAddress"),
                "active": user.get("active", True),
            }
            for user in data
        ]

    def attach_file(
        self,
        issue_key: str,
        file_path: str,
        filename: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        Attach a file to a Jira issue.

        Args:
            issue_key: Issue key (e.g., "ITPROJ-123")
            file_path: Path to file to upload
            filename: Override filename in Jira (default: basename of file_path)

        Returns:
            {'key': 'ITPROJ-123', 'filename': 'report.pdf', 'id': '10001', 'size': 12345}

        Raises:
            FileNotFoundError: If file does not exist
            ValueError: If upload fails
        """
        import os
        from pathlib import Path

        # Validate file exists
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # Use basename if filename not provided
        if filename is None:
            filename = path.name

        # Multipart upload requires different headers than _request()
        url = f"{self.base_url}/rest/api/3/issue/{issue_key}/attachments"
        headers = {
            "Authorization": self.auth_header,
            "X-Atlassian-Token": "no-check",
        }

        with open(file_path, "rb") as f:
            response = with_detail(requests.post(
                url,
                headers=headers,
                files={"file": (filename, f)},
                timeout=30,
            ))

        if response.status_code == 404:
            raise ValueError(f"Issue not found: {issue_key}")

        if response.status_code == 403:
            raise ValueError(f"Attachments disabled or no permission for {issue_key}: {describe_error(response)}")

        if response.status_code == 400:
            error_data = response.json()
            raise ValueError(f"Attachment failed: {error_data}")

        response.raise_for_status()

        # Response is a list with one attachment
        data = response.json()
        attachment = data[0] if data else {}

        return {
            "key": issue_key,
            "filename": attachment.get("filename", filename),
            "id": attachment.get("id"),
            "size": attachment.get("size"),
        }
