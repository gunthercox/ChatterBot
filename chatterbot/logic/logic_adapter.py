from copy import copy
from random import choice
from typing import TYPE_CHECKING, Any

from chatterbot.adapters import Adapter
from chatterbot.storage import StorageAdapter
from chatterbot.search import IndexedTextSearch
from chatterbot.conversation import Statement
from chatterbot import utils

if TYPE_CHECKING:
    from chatterbot.chatterbot import ChatBot


class LogicAdapter(Adapter):
    """
    This is an abstract class that represents the interface
    that all logic adapters should implement.

    :param search_algorithm_name: The name of the search algorithm that should
        be used to search for close matches to the provided input.
        Defaults to the value of ``Search.name``.

    :param maximum_similarity_threshold:
        A score cutoff for deciding whether a match is strong enough. For
        BestMatch, responses scoring at or above this value are considered for
        selection; if none reach it, the highest-scoring response or tied
        responses are still considered. When a default response is configured,
        this value also determines whether the chatbot uses a match instead of
        the default. Scores depend on the search method and are not probabilities.
        Defaults to the selected comparison function's ``default_threshold``,
        or 0.95 when no comparison function is used.

    :param response_selection_method:
          The a response selection method.
          Defaults to ``get_first_response``
    :type response_selection_method: collections.abc.Callable

    :param default_response:
          The default response returned by this logic adapter
          if there is no other possible response to return.
    :type default_response: str or list or tuple
    """

    def __init__(self, chatbot: 'ChatBot', **kwargs: Any) -> None:
        super().__init__(chatbot, **kwargs)
        from chatterbot.response_selection import get_first_response

        self.search_algorithm_name = kwargs.get(
            'search_algorithm_name',
            IndexedTextSearch.name
        )

        self.search_algorithm = self.chatbot.search_algorithms[
            self.search_algorithm_name
        ]

        statement_comparison_function = kwargs.get('statement_comparison_function')

        if statement_comparison_function is not None and hasattr(self.search_algorithm, 'compare_statements'):
            if isinstance(statement_comparison_function, str):
                statement_comparison_function = utils.import_module(
                    statement_comparison_function
                )

            self.search_algorithm = copy(self.search_algorithm)
            self.search_algorithm.compare_statements = statement_comparison_function(
                language=self.chatbot.tagger.language
            )

        comparison_function = getattr(self.search_algorithm, 'compare_statements', None)
        default_threshold = getattr(comparison_function, 'default_threshold', 0.95)

        self.maximum_similarity_threshold = kwargs.get(
            'maximum_similarity_threshold', default_threshold
        )

        if response_selection_method := kwargs.get('response_selection_method'):
            if isinstance(response_selection_method, str):
                # If an import path is provided, import the method
                response_selection_method = utils.import_module(
                    response_selection_method
                )
                kwargs['response_selection_method'] = response_selection_method

        # By default, select the first available response
        self.select_response = kwargs.get(
            'response_selection_method',
            get_first_response
        )

        default_responses = kwargs.get('default_response', [])

        # Convert a single string into a list
        if isinstance(default_responses, str):
            default_responses = [
                default_responses
            ]

        self.default_responses = [
            Statement(text=default) for default in default_responses
        ]

    def can_process(self, statement: Statement) -> bool:
        """
        A preliminary check that is called to determine if a
        logic adapter can process a given statement. By default,
        this method returns true but it can be overridden in
        child classes as needed.
        """
        return True

    def process(
        self,
        statement: Statement,
        additional_response_selection_parameters: dict[str, Any] | None = None
    ) -> Statement:
        """
        Override this method and implement your logic for selecting a response to an input statement.

        A confidence value and the selected response statement should be returned.
        The confidence value represents a rating of how accurate the logic adapter
        expects the selected response to be. Confidence scores are used to select
        the best response from multiple logic adapters.

        The confidence value should be a number between 0 and 1 where 0 is the
        lowest confidence level and 1 is the highest.

        :param statement: An input statement to be processed by the logic adapter.

        :param additional_response_selection_parameters: Parameters to be used when
            filtering results to choose a response from.
        """
        raise self.AdapterMethodNotImplementedError()

    def get_default_response(self, input_statement: Statement, **filters) -> Statement:
        """
        This method is called when a logic adapter is unable to generate any
        other meaningful response.
        """
        if self.default_responses:
            response = choice(self.default_responses)
        else:
            try:
                response = self.chatbot.storage.get_random(**filters)
            except StorageAdapter.EmptyDatabaseException:
                response = input_statement

        self.chatbot.logger.info(
            'No known response to the input was found. Using fallback response "%s".', response.text
        )

        # Set confidence to zero because a random response is selected
        response.confidence = 0

        return response

    @property
    def class_name(self) -> str:
        """
        Return the name of the current logic adapter class.
        This is typically used for logging and debugging.
        """
        return str(self.__class__.__name__)
