# Jira Integration Research for Claude Code

## Overview
This document outlines approaches for integrating Claude Code with Jira to automatically create, modify, update, and close tickets.

## Integration Methods

### 1. Jira REST API
The most flexible approach using direct HTTP requests.

**Pros:**
- Full control over all Jira features
- No additional dependencies
- Works with any Jira instance (Cloud or Server)

**Cons:**
- More code to write
- Need to handle authentication manually

### 2. Atlassian CLI (Command Line Interface)
Official CLI tool from Atlassian.

**Installation:**
```bash
npm install -g @atlassian/jira-cli
```

**Pros:**
- Simple command-line interface
- Handles authentication
- Good for basic operations

**Cons:**
- Limited to CLI functionality
- Requires global installation

### 3. Node.js Libraries

#### jira-client
```bash
npm install jira-client
```

Popular Node.js wrapper for Jira REST API.

#### node-jira
```bash
npm install jira
```

Another popular Jira API wrapper.

## Authentication Methods

### 1. API Token (Recommended for Jira Cloud)
- Generate token at: https://id.atlassian.com/manage-profile/security/api-tokens
- Use with email address for basic auth

### 2. OAuth 2.0
- More complex setup
- Better for production applications
- Supports fine-grained permissions

### 3. Personal Access Tokens (Jira Server/Data Center)
- Similar to API tokens but for on-premise installations

## Common Operations

### Create Issue
```javascript
// Using REST API
POST /rest/api/2/issue
{
  "fields": {
    "project": { "key": "PROJECT_KEY" },
    "summary": "Issue summary",
    "description": "Issue description",
    "issuetype": { "name": "Task" }
  }
}
```

### Update Issue
```javascript
PUT /rest/api/2/issue/{issueIdOrKey}
{
  "fields": {
    "summary": "Updated summary"
  }
}
```

### Add Comment
```javascript
POST /rest/api/2/issue/{issueIdOrKey}/comment
{
  "body": "This is a comment"
}
```

### Transition Issue (e.g., Close)
```javascript
POST /rest/api/2/issue/{issueIdOrKey}/transitions
{
  "transition": { "id": "transition_id" }
}
```

## Recommended Implementation Approach

### 1. Environment Configuration
Create a `.env` file (gitignored) with:
```
JIRA_HOST=https://your-domain.atlassian.net
JIRA_EMAIL=your-email@example.com
JIRA_API_TOKEN=your-api-token
JIRA_PROJECT_KEY=YOUR_PROJECT_KEY
```

### 2. Wrapper Functions
Create a jira-integration module with functions like:
- `createTicket(summary, description, type)`
- `updateTicket(ticketId, fields)`
- `addComment(ticketId, comment)`
- `transitionTicket(ticketId, status)`
- `linkCommitToTicket(ticketId, commitHash)`

### 3. Git Hook Integration
Use git hooks to automatically:
- Parse commit messages for ticket IDs
- Add commit links to tickets
- Update ticket status based on branch names

### 4. Claude Code Integration Points

#### Automatic Ticket Creation
When starting a new feature:
```bash
claude-code create-feature "Add payment validation" --create-jira-ticket
```

#### Commit Message Integration
Parse commits for ticket IDs:
```
feat(PT-123): add payment validation
```

#### PR Integration
When creating PRs, automatically:
- Link PR to Jira ticket
- Update ticket status to "In Review"
- Add PR link as comment

## Security Best Practices

1. **Never commit credentials**
   - Use environment variables
   - Add .env to .gitignore

2. **Use minimal permissions**
   - Create a service account if possible
   - Grant only necessary permissions

3. **Encrypt stored tokens**
   - Consider using system keychain
   - Or encrypted credential storage

4. **Audit logging**
   - Log all Jira operations
   - Include timestamp and action type

## Example Implementation Structure

```
payment-sdk-workspaces/
├── .env                    # Gitignored
├── tools/
│   └── jira-integration/
│       ├── index.js        # Main integration logic
│       ├── auth.js         # Authentication handling
│       ├── operations.js   # CRUD operations
│       └── git-hooks.js    # Git integration
└── .clauderc.json          # Claude configuration
```

## Next Steps

1. Choose integration method (REST API recommended)
2. Set up authentication credentials
3. Create wrapper functions for common operations
4. Implement git hooks for automatic updates
5. Add Claude Code commands for ticket management
6. Test with a sample project

## Sample Configuration File

`.clauderc.json`:
```json
{
  "jira": {
    "enabled": true,
    "host": "${JIRA_HOST}",
    "projectKey": "${JIRA_PROJECT_KEY}",
    "ticketTypes": {
      "feature": "Story",
      "bug": "Bug",
      "task": "Task"
    },
    "transitions": {
      "start": "In Progress",
      "review": "In Review",
      "done": "Done"
    },
    "autoLink": {
      "commits": true,
      "prs": true
    }
  }
}
```

This configuration would allow Claude Code to automatically manage Jira tickets based on your development workflow.