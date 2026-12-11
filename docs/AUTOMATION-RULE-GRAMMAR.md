# Jira Cloud automation rule grammar

What Jira itself saves for each rule component, so `create_automation_rule` specs are built from real shapes and not guesses.
Source: rules built in the Jira UI, exported or read back through `get_automation_rule` (2026-12-11, handoff 2026-12-09_1805).
Values below are synthetic: `<site>` = cloud id, `<pid>` = project id, `<acct>` = account id, field names are placeholders.

Status per shape: **seen** = read from a rule Jira saved; **inferred** = built from a seen shape, not yet saved by Jira.

## Rule envelope

```json
{
  "name": "...", "state": "DISABLED", "description": "",
  "authorAccountId": "<acct>",
  "actor": {"type": "ACCOUNT_ID", "value": "<acct>"},
  "trigger": { ...component... },
  "components": [ ...components, in order... ],
  "canOtherRuleTrigger": false,
  "notifyOnError": "FIRSTERROR",
  "ruleScope": {"resources": ["ari:cloud:jira:<site>:project/<pid>", "..."]}
}
```

- `authorAccountId` **and** `actor` are both required on create; either missing gives a generic 400 (LG-0754).
- Scope: `ruleScope.resources` holds one project ARI per project. Global rules use `ari:cloud:jira::site/<site>`.
- A trigger's `eventFilters` repeats the scope ARIs.
- On create, strip `id`, `parentId`, `conditionParentId`, `connectionId`, `checksum` from every component; keep `schemaVersion`.

## Component envelope

```json
{"component": "TRIGGER|CONDITION|CONDITION_BLOCK|ACTION|BRANCH", "type": "<type>", "value": {...},
 "conditions": [], "children": [], "schemaVersion": N}
```

- Steps inside a branch or an if-block go in `children`. A trigger's or block's own conditions go in `conditions`.

## Triggers

| Type | schemaVersion | value | Status |
|---|---|---|---|
| `jira.issue.event.trigger:worklog` (Work logged) | 1 | `{"actions": ["created", "updated", "deleted"], "eventFilters": [<ARIs>]}` | seen |
| `jira.issue.field.changed` (Field value changed) | 2 | `{"fields": [{"type": "fieldName", "value": "<field>"}], "changeType": "ANY_CHANGE", "actions": ["create", "edit", "transition", "assign"], "eventFilters": [<ARIs>]}` | seen |
| `jira.issue.event.trigger:commented` | 1 | `{"eventTypes": [], "eventFilters": [<ARIs>]}` | seen |
| `jira.issue.event.trigger:transitioned` | 1 | `{"fromStatus": [], "toStatus": [{"type": "NAME", "value": "<status>"}], "eventKey": "jira:issue_updated", "issueEvent": "issue_generic", "eventFilters": [<ARIs>]}` | seen |
| `jira.jql.scheduled` (Scheduled) | 1 | `{"schedule": {"method": "BASIC", "cronExpression": "", "rate": 0, "rateInterval": 86400, "rRule": "BEGIN:VEVENT\nDTSTART;TZID=America/Chicago:<yyyymmddThhmmss>\nRRULE:FREQ=MINUTELY;INTERVAL=30;BYSECOND=0\nEND:VEVENT\n"}, "jql": "<jql>", "executionMode": "jql", "onlyUpdatedIssues": false}` | seen (JQL, every 30 min) |
| same, monthly, "Run a JQL search" unticked | 1 | `{"schedule": {... "rRule": "BEGIN:VEVENT\nDTSTART;TZID=America/Chicago:<yyyymmddThhmmss>\nRRULE:FREQ=MONTHLY;INTERVAL=1;BYHOUR=6;BYMINUTE=0;BYSECOND=0;BYMONTHDAY=1\nEND:VEVENT\n"}, "jql": "", "executionMode": "nosearch", "onlyUpdatedIssues": true}` | seen |
| `jira.manual.trigger.issue` | 3 | `{"inputFromUsers": false, "inputPrompts": [], "groups": [], "issueFilter": null, "jQLFilter": null}` | seen |
| `jira.sla.threshold.trigger` | 1 | `{"customFieldId": "customfield_<n>", "thresholdType": "WILL_BREACH", "thresholdValue": <ms>, "scheduleConfigIdSet": [<n>], "eventFilters": [<ARIs>]}` | seen |

## Conditions

| Type | schemaVersion | value | Status |
|---|---|---|---|
| `jira.jql.condition` | 0 | `"<jql>"` (a bare string) | seen |
| `jira.comparator.condition` (Advanced compare) | 1 | `{"first": "{{smart value}}", "second": "<text>", "operator": "EQUALS"}`; `second` is `""` for empty | seen |
| comparator operators | | `EQUALS`, `NOT_EQUALS`, `GREATER_THAN`, `LESS_THAN` | seen |
| `jira.issue.condition` (Issue fields) | 3 | `{"selectedField": {"type": "ID", "value": "project"}, "selectedFieldType": "project", "comparison": "EQUALS", "compareValue": {"type": "ID", "modifier": null, "value": "<pid>", "multiValue": false, "source": null}}` | seen |
| `jira.condition.container.block` (If/else) | 1 | `null`; each branch is a child | seen |
| `jira.condition.if.block` (component `CONDITION_BLOCK`) | 1 | `{"conditionMatchType": "ALL"}`; its tests in `conditions`, its actions in `children` | seen |

## Actions

| Type | schemaVersion | value | Status |
|---|---|---|---|
| `jira.issue.edit` | 12 | `{"operations": [<op>...], "advancedFields": null, "sendNotifications": false}` | seen |
| `jira.issue.create` | 12 | `{"operations": [<op>...], "advancedFields": "<JSON as a string>", "sendNotifications": false}` | seen |
| `jira.issue.transition` | 11 | `{"operations": [], "advancedFields": null, "sendNotifications": true, "destinationStatus": {"type": "NAME", "value": "<status>"}, "transitionMatch": ""}` | seen |
| `jira.issue.comment` | 2 | `{"comment": "<text>", "publicComment": false, "commentVisibility": null, "sendNotifications": true, "addCommentOnce": true}` | seen |
| `jira.issue.link` | 2 | `{"linkType": "outward:<linkTypeId>", "issue": {"type": "COPY", "value": "created"}}` | seen |
| `jira.edit.request.type` (JSM) | 1 | `{"requestType": {"type": "NAME", "value": "<request type>"}, "sendNotifications": false}` | seen |
| `jira.lookup.issues` | 0 | `{"id": "_customsmartvalue_id_<ms>", "name": {"type": "FREE", "value": "lookupIssues"}, "type": "JQL", "query": {"type": "SMART", "value": "<jql with {{smart values}}>"}, "lazy": false}` | seen |
| `action.send-templated-email` | 1 | `{"to": [{"type": "GROUP_ID", "value": "<group id>", "additional": "GROUP"}], "convertLineBreaks": false, "templateContextData": {"emailName": "...", "subject": "...", "body": "...", "bodyType": "PLAIN_TEXT", "fromEmailAddress": "<site address>", "isCustomFromEmailDomain": "false"}, "sendGroupedEmails": true, "legacyConfig": true}` | seen |

### Field operations (edit and create)

| Operation | Shape | Status |
|---|---|---|
| Set a system field | `{"field": {"type": "ID", "value": "duedate"}, "fieldType": "duedate", "type": "SET", "value": "{{now.plusDays(7)}}"}` | seen |
| Set project / issue type | `{"field": {"type": "ID", "value": "project"}, "fieldType": "project", "type": "SET", "value": {"type": "ID", "value": "<pid>"}}` (same with `issuetype`) | seen |
| Set a custom field by name | `{"field": {"type": "NAME", "value": "<field>"}, "fieldType": "com.atlassian.jira.plugin.system.customfieldtypes:float", "type": "SET", "value": "{{smart value}}"}` | seen |
| Copy from the current issue | `{"field": {"type": "NAME", "value": "<field>"}, "fieldType": "<cf type>", "type": "COPY", "value": {"copyOptions": [], "sourceIssue": "current", "sourceField": {"type": "NAME", "value": "<field>", "fieldType": "<cf type>"}}}` | seen |
| Copy from the parent | as above with `"sourceIssue": "parent"` | seen |
| Copy from the trigger issue | as above with `"sourceIssue": "trigger"` (use inside a branch to read the issue that started the rule) | seen |
| Additional fields | the action's `advancedFields`: a string, e.g. `"{\"fields\":{\"customfield_<n>\":{\"value\":\"<option>\"}}}"` | seen |

- `fieldType` values seen: `summary`, `description`, `project`, `issuetype`, `duedate`, and `com.atlassian.jira.plugin.system.customfieldtypes:` `float`, `select`, `datepicker`.
- Inside a branch, `current` is the branch's issue; `trigger` is the issue that started the rule.

## Branches

| Type | schemaVersion | value | Status |
|---|---|---|---|
| `jira.issue.related` For: Parent | 1 | `{"relatedType": "parent", "jql": "", "linkTypes": [], "onlyUpdatedIssues": false, "similarityLimit": 40, "compareValue": 0}` | seen |
| same, recently created issue | 1 | `"relatedType": "recentlycreated"` | seen |

## Traps

- **Rules made in Studio are not listed** by `rule/summary` (they carry the tag `IS_RULE_AN_ORCHESTRATION`), but `GET rule/{uuid}` reads them and delete works.
- Rules built in Studio or by the AI builder are saved **ENABLED** with a **site-wide** scope unless changed. A template rule left that way runs on live issues. Disable or delete it at once after the export.
- `delete_automation_rule` refuses an enabled rule: disable first.
- A scheduled trigger with `executionMode: "nosearch"` produces no issue, so issue branches and issue actions after it have nothing to act on (the editor warns "needs to be produced earlier in the flow ... Issue"). Use `executionMode: "jql"` with a JQL, or a lookup, to give it issues.
