# Jira + Claude Code Implementation Guide

## Quick Start Implementation

### Step 1: Install Dependencies

Add to your payment-sdk-workspaces:
```bash
npm install jira-client dotenv
```

### Step 2: Create Jira Integration Module

Create `tools/jira/index.js`:
```javascript
const JiraClient = require('jira-client');
require('dotenv').config();

class JiraIntegration {
  constructor() {
    this.jira = new JiraClient({
      protocol: 'https',
      host: process.env.JIRA_HOST.replace('https://', ''),
      username: process.env.JIRA_EMAIL,
      password: process.env.JIRA_API_TOKEN,
      apiVersion: '2',
      strictSSL: true
    });
  }

  async createTicket(summary, description, issueType = 'Task') {
    try {
      const issue = await this.jira.addNewIssue({
        fields: {
          project: { key: process.env.JIRA_PROJECT_KEY },
          summary: summary,
          description: description,
          issuetype: { name: issueType }
        }
      });
      return issue;
    } catch (error) {
      console.error('Error creating Jira ticket:', error);
      throw error;
    }
  }

  async updateTicket(issueKey, fields) {
    try {
      await this.jira.updateIssue(issueKey, { fields });
      return { success: true };
    } catch (error) {
      console.error('Error updating Jira ticket:', error);
      throw error;
    }
  }

  async addComment(issueKey, comment) {
    try {
      await this.jira.addComment(issueKey, comment);
      return { success: true };
    } catch (error) {
      console.error('Error adding comment:', error);
      throw error;
    }
  }

  async transitionTicket(issueKey, transitionName) {
    try {
      // Get available transitions
      const transitions = await this.jira.listTransitions(issueKey);
      const transition = transitions.transitions.find(t => 
        t.name.toLowerCase() === transitionName.toLowerCase()
      );
      
      if (!transition) {
        throw new Error(`Transition "${transitionName}" not found`);
      }

      await this.jira.transitionIssue(issueKey, {
        transition: { id: transition.id }
      });
      return { success: true };
    } catch (error) {
      console.error('Error transitioning ticket:', error);
      throw error;
    }
  }

  async linkPR(issueKey, prUrl, prTitle) {
    const comment = `Pull Request: [${prTitle}|${prUrl}]`;
    await this.addComment(issueKey, comment);
  }
}

module.exports = JiraIntegration;
```

### Step 3: Create CLI Commands

Create `tools/jira/cli.js`:
```javascript
#!/usr/bin/env node
const JiraIntegration = require('./index');
const jira = new JiraIntegration();

const command = process.argv[2];
const args = process.argv.slice(3);

async function main() {
  switch (command) {
    case 'create':
      const [summary, description, type] = args;
      const issue = await jira.createTicket(summary, description, type);
      console.log(`Created ticket: ${issue.key}`);
      break;
      
    case 'comment':
      const [issueKey, ...commentParts] = args;
      const comment = commentParts.join(' ');
      await jira.addComment(issueKey, comment);
      console.log(`Added comment to ${issueKey}`);
      break;
      
    case 'transition':
      const [ticketKey, status] = args;
      await jira.transitionTicket(ticketKey, status);
      console.log(`Transitioned ${ticketKey} to ${status}`);
      break;
      
    default:
      console.log('Usage: jira [create|comment|transition] [args...]');
  }
}

main().catch(console.error);
```

### Step 4: Git Hooks Integration

Create `.gitmessage` template:
```
# <type>(<scope>): <subject>
# 
# Jira: <TICKET-ID>
# 
# <body>
# 
# <footer>
```

Create `tools/jira/git-hooks/commit-msg`:
```bash
#!/bin/bash
# Parse Jira ticket from commit message and add comment

COMMIT_MSG_FILE=$1
COMMIT_MSG=$(cat $COMMIT_MSG_FILE)

# Extract Jira ticket ID (e.g., PT-123)
TICKET_ID=$(echo "$COMMIT_MSG" | grep -oE '[A-Z]+-[0-9]+' | head -1)

if [ ! -z "$TICKET_ID" ]; then
  # Add commit info to Jira ticket
  COMMIT_HASH=$(git rev-parse HEAD)
  BRANCH=$(git branch --show-current)
  
  node tools/jira/cli.js comment "$TICKET_ID" "Commit: $COMMIT_HASH on branch $BRANCH"
fi
```

### Step 5: Integration with Claude Code

Add to CLAUDE.md:
```markdown
## Jira Integration

### Automatic Ticket Management
When working on features, Claude Code can automatically:
- Create Jira tickets for new features
- Update ticket status based on git flow
- Add commit and PR links to tickets

### Commands
```bash
# Create a new ticket
node tools/jira/cli.js create "Feature summary" "Description" "Story"

# Add comment to ticket
node tools/jira/cli.js comment PT-123 "Started implementation"

# Transition ticket status
node tools/jira/cli.js transition PT-123 "In Progress"
```

### Workflow Example
1. Start feature: Creates ticket, sets to "In Progress"
2. Create PR: Adds PR link to ticket, transitions to "In Review"
3. Merge PR: Transitions to "Done", adds merge commit
```

### Step 6: Environment Setup

Create `.env`:
```
JIRA_HOST=https://cloudbeds.atlassian.net
JIRA_EMAIL=your-email@cloudbeds.com
JIRA_API_TOKEN=your-api-token-here
JIRA_PROJECT_KEY=PT
```

### Step 7: Enhanced Git Workflow

Create `tools/jira/git-flow.js`:
```javascript
const JiraIntegration = require('./index');
const { execSync } = require('child_process');

class JiraGitFlow {
  constructor() {
    this.jira = new JiraIntegration();
  }

  async startFeature(ticketId, featureName) {
    // Create branch
    const branchName = `feature/${ticketId}-${featureName}`;
    execSync(`git checkout -b ${branchName}`);
    
    // Update Jira ticket
    await this.jira.transitionTicket(ticketId, 'In Progress');
    await this.jira.addComment(ticketId, 
      `Development started on branch: ${branchName}`
    );
  }

  async createPR(ticketId, prUrl, prTitle) {
    await this.jira.linkPR(ticketId, prUrl, prTitle);
    await this.jira.transitionTicket(ticketId, 'In Review');
  }

  async completePR(ticketId, mergeCommit) {
    await this.jira.addComment(ticketId, 
      `PR merged with commit: ${mergeCommit}`
    );
    await this.jira.transitionTicket(ticketId, 'Done');
  }
}
```

## Usage Examples for Claude Code

### 1. Starting a New Feature
```bash
# Claude Code can run:
node tools/jira/cli.js create "Add payment validation" "Implement validation for payment forms" "Story"
# Returns: PT-456

# Then create branch:
git checkout -b feature/PT-456-payment-validation

# Update ticket:
node tools/jira/cli.js transition PT-456 "In Progress"
```

### 2. During Development
```bash
# Commits automatically link to Jira
git commit -m "feat(PT-456): add validation logic"

# Claude adds implementation notes
node tools/jira/cli.js comment PT-456 "Implemented validation for credit card fields"
```

### 3. Creating PR
```bash
# When creating PR, Claude runs:
gh pr create --title "PT-456: Add payment validation"

# Then updates Jira:
node tools/jira/cli.js comment PT-456 "PR created: https://github.com/..."
node tools/jira/cli.js transition PT-456 "In Review"
```

### 4. After Merge
```bash
# Claude updates ticket to Done
node tools/jira/cli.js transition PT-456 "Done"
node tools/jira/cli.js comment PT-456 "Feature completed and merged to main"
```

## Advanced Features

### Auto-detect Ticket from Branch
```javascript
function getTicketFromBranch() {
  const branch = execSync('git branch --show-current').toString().trim();
  const match = branch.match(/([A-Z]+-[0-9]+)/);
  return match ? match[1] : null;
}
```

### Batch Operations
```javascript
async function updateMultipleTickets(ticketIds, status) {
  for (const ticketId of ticketIds) {
    await jira.transitionTicket(ticketId, status);
  }
}
```

### Error Handling
```javascript
try {
  await jira.createTicket(summary, description);
} catch (error) {
  if (error.statusCode === 401) {
    console.error('Authentication failed. Check your Jira credentials.');
  } else if (error.statusCode === 404) {
    console.error('Jira project not found. Check JIRA_PROJECT_KEY.');
  } else {
    console.error('Jira operation failed:', error.message);
  }
}
```

This implementation provides a complete integration between Claude Code and Jira, allowing for seamless ticket management throughout the development workflow.