# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

import boto3
from strands.types.exceptions import ModelThrottledException
from strands_tools.sleep import sleep

from app.utils.genai_config import genai_config
from app.utils.genai_security import sanitize_prompt_input

THROTTLE_ATTEMPTS = 4
THROTTLE_WAIT_TIME = 2


class SimpleLLM:
    def __init__(self, model_id: str, region_name: str, ask_attempt: int = 0):
        """
        Args:
            model_id: bedrock model id
            region_name: region name
            ask_attempt: which attempt is this after throttle exception

        """
        self.model_id = model_id
        self.ask_attempt = ask_attempt
        self.bedrock = boto3.client("bedrock-runtime", region_name)

    def converse(self, user_input: str) -> str | None:
        if not genai_config.is_genai_enabled():
            return None
        return (
            ask(self.bedrock, self.model_id, user_input, self.ask_attempt) if user_input else None
        )


def ask(bedrock, model_id: str, question: str, ask_attempt: int) -> str:
    """
    Simple utility to ask a question to the model
    Args:
        bedrock: bedrock client
        model_id: bedrock model id
        question: question you want to pose to that model
        ask_attempt: which attempt is this after throttle exception

    Returns: the answer as a string
    """
    if not genai_config.is_genai_enabled():
        raise RuntimeError("GenAI is currently disabled")

    # Sanitize input before sending to LLM
    sanitization_result = sanitize_prompt_input(question)
    if sanitization_result.blocked:
        raise ValueError(f"Input blocked by security filter: {sanitization_result.block_reason}")

    messages = [{"role": "user", "content": [{"text": sanitization_result.sanitized_text}]}]
    try:
        response = bedrock.converse(
            modelId=model_id,
            messages=messages,
            **genai_config.get_guardrail_converse_kwargs(),
        )
    except ModelThrottledException as mx:
        if ask_attempt >= THROTTLE_ATTEMPTS:
            raise mx
        else:
            sleep(THROTTLE_WAIT_TIME)
            return ask(bedrock, model_id, question, ask_attempt + 1)
    return response["output"]["message"]["content"][0]["text"]
