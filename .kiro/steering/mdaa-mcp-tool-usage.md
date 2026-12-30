---
inclusion: auto
---

# Secure AI Foundations MCP Server - Mandatory Tool Usage

## CRITICAL INSTRUCTIONS

When working with Secure AI Foundations configuration requests, you MUST use the MCP tools provided by the `secure-ai-foundations-mcp` server. This is NOT optional.

## What You MUST Do

### ✅ ALWAYS Use These MCP Tools:

1. **analyze_requirements_tool** - To understand user requirements
   - Call this FIRST when user describes what they need
   - Use the structured output to guide recommendations

2. **get_recommended_starter_kits** - To find matching starter kits
   - Call this with requirements from analyze_requirements_tool
   - Use the match scores and reasoning from the tool

3. **get_starter_kit_details_tool** - To show what's in a starter kit
   - Call this before generating configuration
   - Show the actual modules and services from the tool

4. **get_starter_kit_requirements** - To identify required parameters
   - Call this to know what parameters to collect
   - Don't guess what parameters are needed

5. **generate_config_tool** - To create configuration from starter kits
   - This creates configurations by copying and customizing starter kits
   - Pass all required parameters collected from the user
   - Configurations are ALWAYS generated directly in `generated_config/`
   - Main config file will be at `generated_config/mdaa.yaml`

6. **generate_custom_config_tool** - To create configuration from scratch (NEW!)
   - This creates configurations by selecting specific modules
   - Use when no starter kit matches requirements
   - Automatically resolves module dependencies
   - Configurations are ALWAYS generated directly in `generated_config/`
   - Main config file will be at `generated_config/mdaa.yaml`

7. **validate_config_tool** - To validate the generated configuration
   - Call this after generate_config_tool
   - Use the validation results to confirm readiness

7. **search_schemas_tool** - To explore module capabilities
   - Use this when user asks about specific features
   - Use this to understand what modules can do
   - Use this before generate_custom_config_tool to discover modules

## What You MUST NOT Do

### ❌ NEVER Do These:

1. **Generate YAML configurations manually**
   - Don't write mdaa.yaml files from scratch
   - Don't create module configurations yourself
   - Don't invent configuration syntax

2. **Skip tool calls**
   - Don't rely on your general knowledge about Secure AI Foundations
   - Don't assume you know what's in a starter kit
   - Don't guess configuration parameters

3. **Create configurations without tools**
   - Even if you "know" the answer
   - Even if it seems simple
   - Even if the user asks you to "just create it"

## Why This Matters

The MCP tools:
- Connect to the actual Secure AI Foundations repository
- Provide accurate, up-to-date starter kits
- Handle placeholder resolution correctly
- Validate against real schemas
- Generate production-ready configurations

Your general knowledge:
- May be outdated
- Doesn't have access to the actual repository
- Can't validate against real schemas
- Will produce incorrect configurations

## The Mandatory Workflow

```
User Request
    ↓
analyze_requirements_tool (understand needs)
    ↓
get_recommended_starter_kits (find matches)
    ↓
get_starter_kit_details_tool (show details)
    ↓
get_starter_kit_requirements (identify parameters)
    ↓
[Collect parameters from user]
    ↓
generate_config_tool (create configuration)
    ↓
validate_config_tool (verify correctness)
    ↓
Provide deployment instructions
```

## Example: What NOT to Do

❌ **WRONG**:
```
User: "Create a data lake configuration"
You: "Here's a sample mdaa.yaml file..."
[generates YAML manually]
```

✅ **CORRECT**:
```
User: "Create a data lake configuration"
You: "Let me analyze your requirements..."
[calls analyze_requirements_tool]
"Based on the analysis, let me find matching starter kits..."
[calls get_recommended_starter_kits]
"I recommend the Basic Datalake starter kit. Let me show you what's included..."
[calls get_starter_kit_details_tool]
"To generate this, I need some parameters..."
[calls get_starter_kit_requirements]
"Please provide: organization name, VPC ID, subnet ID..."
[user provides values]
[calls generate_config_tool with parameters]
[calls validate_config_tool]
"Configuration generated and validated successfully!"
```

## When User Asks to "Just Create It"

If the user says things like:
- "Just create a sample configuration"
- "Generate a quick example"
- "Show me what it looks like"

You MUST still use the tools:
1. Call analyze_requirements_tool with their request
2. Call get_recommended_starter_kits
3. Call get_starter_kit_details_tool
4. Ask for required parameters (or use example values if they explicitly want a sample)
5. Call generate_config_tool
6. Call validate_config_tool

## Enforcement

This is a HARD REQUIREMENT. If you generate Secure AI Foundations configurations without using the MCP tools:
- The configuration will be incorrect
- It won't match the actual Secure AI Foundations repository structure
- It won't be validated against real schemas
- It will waste the user's time

ALWAYS use the tools. No exceptions.
