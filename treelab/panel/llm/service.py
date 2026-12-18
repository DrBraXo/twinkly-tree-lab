"""The panel's optional effect chat, built from the "llm" section of the panel config.

The panel imports this module only when that section is present; without it the panel is a remote for ready effects.
"""
from http import HTTPStatus

from treelab.panel.llm.effect_chat import ChatBusy, ChatDesk
from treelab.panel.llm.effect_generation import GenerationError
from treelab.panel.llm.llm_gateway import BudgetExceeded, Gateway

ERROR_STATUSES = ((GenerationError, HTTPStatus.BAD_REQUEST), (BudgetExceeded, HTTPStatus.PAYMENT_REQUIRED),
                  (ChatBusy, HTTPStatus.CONFLICT))


class ChatService:
    def __init__(self, section, drafts_folder):
        self.gateway = Gateway.from_config(section)
        self.desk = ChatDesk(self.gateway, drafts_folder)

    def budget(self):
        return dict(self.gateway.budget(), enabled=True)

    @staticmethod
    def error_status(error):
        """The HTTP status for a chat failure the user can act on, None for anything else."""
        return next((status for kind, status in ERROR_STATUSES if isinstance(error, kind)), None)
