from openai import AsyncOpenAI
from .registry import AssistantMode, CoachMode, CVMode, Mode, TranscriberMode


class ModeRegistry:
    def __init__(self):
        self.modes = {
            "cv": CVMode,
            "coach": CoachMode,
            "assistant": AssistantMode,
            "transcriber": TranscriberMode,
        }

    def create_handler(self, mode: str, client: AsyncOpenAI, model_name: str) -> Mode:
        mode_class = self.modes.get(mode)
        if not mode_class:
            raise ValueError(f"Непознат режим: {mode}")
        return mode_class(client, model_name)

    def reset_mode(self, mode: str) -> None:
        # Ако има нужда от специално изчистване
        pass
