from typing import TYPE_CHECKING

from chatterbot.logic import LogicAdapter
from chatterbot.conversation import Statement
from chatterbot import filters

if TYPE_CHECKING:
    from chatterbot.chatterbot import ChatBot


class BestMatch(LogicAdapter):
    """
    A logic adapter that returns a response based on known responses to
    the closest matches to the input statement.

    :param excluded_words:
        Words that must not appear in retrieved responses. These are combined
        with any ``exclude_text_words`` supplied for an individual request.
    :type excluded_words: list

    Candidates at or above ``maximum_similarity_threshold`` are eligible for
    response selection. If none reach the threshold, only candidates tied for
    the highest confidence are eligible.
    """

    def __init__(self, chatbot: 'ChatBot', **kwargs):
        super().__init__(chatbot, **kwargs)

        self.excluded_words = kwargs.get('excluded_words')

    def process(self, input_statement: Statement, additional_response_selection_parameters=None) -> Statement:
        response_parameters = dict(additional_response_selection_parameters or {})
        recent_repeated_responses = filters.get_recent_repeated_responses(
            self.chatbot, input_statement.conversation
        )
        response_parameters['exclude_text'] = (
            list(response_parameters.get('exclude_text') or []) + recent_repeated_responses
        )
        response_parameters['exclude_text_words'] = (
            list(response_parameters.get('exclude_text_words') or []) + list(self.excluded_words or [])
        )
        response_parameters.setdefault('persona_not_startswith', 'bot:')

        candidates = list(self.search_algorithm.find_responses(input_statement, **response_parameters))
        if not candidates:
            return self.get_default_response(input_statement, **response_parameters)

        best_confidence = max(candidate.confidence for candidate in candidates)
        minimum_confidence = min(best_confidence, self.maximum_similarity_threshold)
        candidates = [candidate for candidate in candidates if candidate.confidence >= minimum_confidence]
        candidates.sort(key=lambda candidate: candidate.confidence, reverse=True)

        response = self.select_response(input_statement, candidates, self.chatbot.storage)
        self.chatbot.logger.info('Selecting "%s" from %s response candidates with confidence %s.',
                                 response.text, len(candidates), response.confidence)
        return response
