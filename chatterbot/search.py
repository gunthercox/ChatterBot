from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from chatterbot.conversation import Statement as _Statement

if TYPE_CHECKING:
    from chatterbot.chatterbot import ChatBot


def _find_text_responses(
    search: Any,
    input_statement: _Statement,
    search_parameters: dict[str, Any],
) -> Iterator[Any]:
    for statement in search.chatbot.storage.filter(**search_parameters):
        if not statement.in_response_to:
            continue
        confidence = search.compare_statements.compare_text(
            input_statement.text, statement.in_response_to
        )
        if confidence > 0:
            statement.confidence = confidence
            yield statement


class IndexedTextSearch:
    """
    :param statement_comparison_function: A comparison class.
        Defaults to ``LevenshteinDistance``.

    :param search_page_size:
        The maximum number of records to load into memory at a time when searching.
        Defaults to 1000
    """

    name = 'indexed_text_search'

    def __init__(self, chatbot: 'ChatBot', **kwargs: Any) -> None:
        from chatterbot.comparisons import LevenshteinDistance

        self.chatbot = chatbot

        statement_comparison_function = kwargs.get(
            'statement_comparison_function',
            LevenshteinDistance
        )

        self.compare_statements = statement_comparison_function(
            language=self.chatbot.tagger.language
        )

        self.search_page_size = kwargs.get(
            'search_page_size', 1000
        )

    def find_responses(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """Yield response statements scored against their input context."""
        search_parameters = {
            'search_in_response_to_contains': input_statement.search_text,
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size,
        }
        search_parameters.update(additional_parameters)
        return _find_text_responses(self, input_statement, search_parameters)

    def search(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """
        Search for close matches to the input. Confidence scores for
        subsequent results will order of increasing value.

        :param input_statement: A statement.
        :type input_statement: chatterbot.conversation.Statement

        :param **additional_parameters: Additional parameters to be passed
            to the ``filter`` method of the storage adapter when searching.

        :rtype: Generator yielding one closest matching statement at a time.
        """
        self.chatbot.logger.info('Beginning search for close text match')

        search_parameters = {
            'search_in_response_to_contains': input_statement.search_text,
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size
        }

        if additional_parameters:
            search_parameters.update(additional_parameters)

        statement_list = self.chatbot.storage.filter(**search_parameters)

        best_confidence_so_far = 0

        self.chatbot.logger.info('Processing search results')

        # Find the closest matching known statement
        for statement in statement_list:
            confidence = self.compare_statements.compare_text(
                input_statement.text, statement.in_response_to
            )

            if confidence > best_confidence_so_far:
                best_confidence_so_far = confidence
                statement.confidence = confidence

                self.chatbot.logger.info('Similar text found: {} {}'.format(
                    statement.in_response_to, confidence
                ))

                yield statement

                if confidence >= 1.0:
                    self.chatbot.logger.info('Exact match found, stopping search')
                    break


class TextSearch:
    """
    :param statement_comparison_function: A comparison class.
        Defaults to ``LevenshteinDistance``.

    :param search_page_size:
        The maximum number of records to load into memory at a time when searching.
        Defaults to 1000
    """

    name = 'text_search'

    def __init__(self, chatbot: 'ChatBot', **kwargs: Any) -> None:
        from chatterbot.comparisons import LevenshteinDistance

        self.chatbot = chatbot

        statement_comparison_function = kwargs.get(
            'statement_comparison_function',
            LevenshteinDistance
        )

        self.compare_statements = statement_comparison_function(
            language=self.chatbot.tagger.language
        )

        self.search_page_size = kwargs.get(
            'search_page_size', 1000
        )

    def find_responses(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """Yield response statements scored against their input context."""
        search_parameters = {
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size,
        }
        search_parameters.update(additional_parameters)
        return _find_text_responses(self, input_statement, search_parameters)

    def search(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """
        Search for close matches to the input. Confidence scores for
        subsequent results will order of increasing value.

        :param input_statement: A statement.
        :type input_statement: chatterbot.conversation.Statement

        :param **additional_parameters: Additional parameters to be passed
            to the ``filter`` method of the storage adapter when searching.

        :rtype: Generator yielding one closest matching statement at a time.
        """
        self.chatbot.logger.info('Beginning search for close text match')

        search_parameters = {
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size
        }

        if additional_parameters:
            search_parameters.update(additional_parameters)

        statement_list = self.chatbot.storage.filter(**search_parameters)

        best_confidence_so_far = 0

        self.chatbot.logger.info('Processing search results')

        # Find the closest matching known statement
        for statement in statement_list:
            confidence = self.compare_statements.compare_text(
                input_statement.text, statement.in_response_to
            )

            if confidence > best_confidence_so_far:
                best_confidence_so_far = confidence
                statement.confidence = confidence

                self.chatbot.logger.info('Similar text found: {} {}'.format(
                    statement.text, confidence
                ))

                yield statement

                if confidence >= 1.0:
                    self.chatbot.logger.info('Exact match found, stopping search')
                    break


class SemanticVectorSearch:
    """
    Semantic vector search for storage adapters that use vector embeddings.
    Does not require a tagger or comparison function - relies on the storage
    adapter's native vector similarity search capabilities.

    This search algorithm is designed for vector-based storage adapters like
    RedisVectorStorageAdapter. It retrieves responses by the similarity of their
    input context and uses confidence scores supplied by the storage adapter.

    :param search_page_size:
        The maximum number of records to load into memory at a time when searching.
        Defaults to 1000
    """

    name = 'semantic_vector_search'

    def __init__(self, chatbot: 'ChatBot', **kwargs: Any) -> None:
        self.chatbot = chatbot

        self.search_page_size = kwargs.get(
            'search_page_size', 1000
        )

    def find_responses(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """Yield response statements scored by vector similarity."""
        search_parameters = {
            'search_in_response_to_contains': input_statement.text,
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size,
        }
        search_parameters.update(additional_parameters)
        return (
            statement for statement in self.chatbot.storage.filter(**search_parameters)
            if statement.in_response_to and statement.confidence > 0
        )

    def search(
        self,
        input_statement: _Statement,
        **additional_parameters: Any
    ) -> Iterator[Any]:
        """
        Search for semantically similar statements using vector similarity.
        Confidence scores are calculated by the storage adapter based on
        vector distances and returned in the results.

        :param input_statement: A statement.
        :type input_statement: chatterbot.conversation.Statement

        :param **additional_parameters: Additional parameters to be passed
            to the ``filter`` method of the storage adapter when searching.

        :rtype: Generator yielding one closest matching statement at a time.
        """
        self.chatbot.logger.info('Beginning semantic vector search')

        search_parameters = {
            'search_in_response_to_contains': input_statement.text,
            'persona_not_startswith': 'bot:',
            'page_size': self.search_page_size
        }

        if additional_parameters:
            search_parameters.update(additional_parameters)

        statement_list = self.chatbot.storage.filter(**search_parameters)

        best_confidence_so_far = 0

        self.chatbot.logger.info('Processing search results')

        # Yield statements with confidence scores from vector similarity
        for statement in statement_list:
            # Confidence is set by the storage adapter during filter()
            confidence = statement.confidence

            if confidence > best_confidence_so_far:
                best_confidence_so_far = confidence

                self.chatbot.logger.info('Similar statement found: {} {}'.format(
                    statement.in_response_to, confidence
                ))

                yield statement

                if confidence >= 1.0:
                    self.chatbot.logger.info('Exact match found, stopping search')
                    break
