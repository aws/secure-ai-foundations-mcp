---
inclusion: always
---

# Secure AI Foundations Configuration Generation Policy

Follow this complete workflow for Secure AI Foundations configuration generation:

## Step 1: Analyze Requirements
When `analyze_requirements_tool` returns results:

1. CHECK the confidence score first:
   - `confidence_score` < 0.7 = LOW confidence
   - `validation.confidence_level` = "low" or "very_low" = LOW confidence

2. If confidence is LOW:
   - STOP and present clarification questions to the user
   - DO NOT call additional tools like `get_recommended_starter_kits`
   - Share the `clarification_questions` array from the analysis
   - Explain why more context is needed
   - Wait for user input

3. If confidence is HIGH (≥ 0.7):
   - Proceed to Step 2: Starter Kit Matching

## Step 2: Present Clarification Questions (if needed)
Format questions clearly for the user:
- Group by priority (high, medium, low)
- Include suggested answers when available
- Explain why each question matters
- After user responds, re-run analysis and verify confidence improved

## Step 3: Starter Kit Matching (Module-Based)

Use `get_recommended_starter_kits` to find matches based on module overlap.

CRITICAL: The tool returns a "decision" field with a "tool" field. Call the exact tool specified. Do not second-guess.

### Response Structure
```json
{
  "decision": {
    "action": "use_starter_kit" | "offer_extension" | "build_custom",
    "tool": "generate_config_tool" | "generate_custom_config_tool",
    "next_step": "Exact instructions",
    "do_not": "What NOT to do"
  },
  "top_match_score": 0.85
}
```

### Follow the Decision

**If decision.action = "use_starter_kit"**:
- decision.tool = "generate_config_tool"
- Present the recommended starter kit
- Ask user for parameters
- Call the tool specified in decision.tool with starter_kit_name from decision
- DO NOT search for schemas
- DO NOT call generate_custom_config_tool

**If decision.action = "offer_extension"**:
- Present starter kit as baseline
- Ask: "Use as-is OR extend?"
- If as-is: Call decision.if_as_is.tool (generate_config_tool)
- If extend: Call decision.if_extend.tool (generate_custom_config_tool)
- DO NOT decide for the user

**If decision.action = "build_custom"**:
- decision.tool = "generate_custom_config_tool"
- Explain no good match (show the score)
- The decision response includes `resolved_modules` — these are the EXACT module names to use
- If `unmapped_services` is non-empty, tell the user those AWS services don't have Secure AI Foundations modules
- ASK the user for: organization name, vpc_id, subnet_id, environment BEFORE generating
- Call generate_custom_config_tool with the EXACT module names from `resolved_modules`
- DO NOT invent or guess module names — use ONLY the names in `resolved_modules`
- DO NOT call search_schemas_tool
- DO NOT use placeholder values like "your-org-name" — always ask the user
- DO NOT look at starter kit details again
- DO NOT call generate_config_tool

## Step 4: Configuration Generation

Call the tool specified in decision.tool. DO NOT deviate.

### Path A: decision.tool = "generate_config_tool"
1. Present recommendation with score and reasoning
2. Explain what modules are included
3. Ask: "Would you like me to generate this configuration?"
4. Request required parameters (organization, vpc_id, subnet_id, environment)
5. Call `generate_config_tool` with starter_kit_name from decision
6. DO NOT search for schemas - redundant and wasteful
7. DO NOT call generate_custom_config_tool

### Path B: decision.action = "offer_extension"
1. Present starter kit as baseline
2. List what's included
3. Ask user: "Use starter kit as-is OR extend with additional modules?"
4. If user chooses as-is:
   - Call decision.if_as_is.tool (generate_config_tool)
5. If user chooses extend:
   - Use `search_schemas_tool` to find additional module names
   - Call decision.if_extend.tool (generate_custom_config_tool) with combined module list

### Path C: decision.tool = "generate_custom_config_tool"
1. Explain why no starter kit matches (show score)
2. Show the user the `resolved_modules` list from the decision — these are the EXACT Secure AI Foundations module names
3. If `unmapped_services` is non-empty, inform the user those AWS services don't have Secure AI Foundations modules
4. ASK the user for: organization name (globally unique, lowercase, max 20 chars), vpc_id, subnet_id, and environment
5. WAIT for user response — do NOT proceed without real values
6. Call `generate_custom_config_tool` with the EXACT module names from `resolved_modules` and user-provided parameters
7. DO NOT invent or guess module names — use ONLY the names in `resolved_modules`
8. DO NOT call search_schemas_tool
9. DO NOT use placeholder values like "your-org-name" for organization
10. DO NOT reconsider starter kits — decision is made
11. DO NOT call generate_config_tool

## Step 5: Placeholder Resolution
After generating configuration:
1. System identifies missing placeholder values
2. Ask user for required values (vpc_id, subnet_id, etc.)
3. Fill in placeholders

## Step 6: Validation
1. Run `validate_config_tool` (performs CDK synth)
2. Report validation results
3. If errors, help user fix them

## Step 7: Deployment Instructions
Generate deployment instructions according to Secure AI Foundations standards

## Critical Rules

### DO NOT:
- Search for schemas after recommending a starter kit (redundant)
- Search for schemas individually when building custom config (generate_custom_config_tool resolves modules internally)
- Generate config without asking for confirmation
- Use custom config when a good starter kit exists (score ≥ 0.8)
- Use placeholder values like "your-org-name" — always ask the user for real values
- Call generate_custom_config_tool without first asking the user for organization, vpc_id, subnet_id
- Skip validation before deployment

### DO:
- Always check confidence before proceeding
- Present match scores and reasoning transparently
- Ask for confirmation before generating
- Validate configurations before deployment
- Provide clear deployment instructions

## Goal
Efficient, transparent workflow that leverages curated starter kits when possible, extends them when needed, and builds from scratch only when necessary.
