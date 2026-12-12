from collections.abc import Iterable as _Iterable
import logging
import random
from typing import Any

from chatterbot.conversation import Statement as _Statement


class StorageAdapter(object):
    """
    This is an abstract class that represents the interface
    that all storage adapters should implement.
    """

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Initialize common attributes shared by all storage adapters.

        :param str tagger_language: The language that the tagger uses to remove stopwords.
        """
        self.logger = kwargs.get('logger', logging.getLogger(__name__))

        self.raise_on_missing_search_text = kwargs.get(
            'raise_on_missing_search_text', True
        )

    def get_model(self, model_name):
        """
        Return the model class for a given model name.

        model_name is case insensitive.
        """
        get_model_method = getattr(self, 'get_%s_model' % (
            model_name.lower(),
        ))

        return get_model_method()

    def get_object(self, object_name):
        """
        Return the class for a given object name.

        object_name is case insensitive.
        """
        get_model_method = getattr(self, 'get_%s_object' % (
            object_name.lower(),
        ))

        return get_model_method()

    def get_statement_object(self) -> type[_Statement]:
        from chatterbot.conversation import Statement

        StatementModel = self.get_model('statement')

        Statement.statement_field_names.extend(
            StatementModel.extra_statement_field_names
        )

        return Statement

    def count(self) -> int:
        """
        Return the number of entries in the database.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `count` method is not implemented by this adapter.'
        )

    def remove(self, statement_text: str) -> None:
        """
        Removes the statement that matches the input text.
        Removes any responses from statements where the response text matches
        the input text.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `remove` method is not implemented by this adapter.'
        )

    def filter(self, **kwargs):
        """
        Returns a list of objects from the database.
        The kwargs parameter can contain any number
        of attributes. Only objects which contain
        all listed attributes and in which all values
        match for all listed attributes will be returned.

        :param page_size: The maximum number of records to load into
            memory at once when returning results.
            Defaults to 1000

        :param order_by: The field name that should be used to determine
            the order that results are returned in.
            Defaults to None

        :param tags: A list of tags. When specified, the results will only
            include statements that have a tag in the provided list.
            Defaults to [] (empty list)

        :param exclude_text: If the ``text`` of a statement is an exact match
            for the value of this parameter the statement will not be
            included in the result set.
            Defaults to None

        :param exclude_text_words: If the ``text`` of a statement contains a
            word from this list then the statement will not be included in
            the result set.
            Defaults to [] (empty list)

        :param persona_not_startswith: If the ``persona`` field of a
            statement starts with the value specified by this parameter,
            then the statement will not be returned in the result set.
            Defaults to None

        :param search_text_contains: If the ``search_text`` field of a
            statement contains a word that is in the string provided to
            this parameter, then the statement will be included in the
            result set.
            Defaults to None

        :param search_in_response_to: If the ``search_in_response_to`` field
            of a statement contains a word that is in the string provided to
            this parameter, then the statement will be included in the
            result set.
            Defaults to None
        """
        raise self.AdapterMethodNotImplementedError(
            'The `filter` method is not implemented by this adapter.'
        )

    def create(self, **kwargs):
        """
        Creates a new statement matching the keyword arguments specified.
        Returns the created statement.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `create` method is not implemented by this adapter.'
        )

    def create_many(self, statements: _Iterable[_Statement]) -> None:
        """
        Creates multiple statement entries.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `create_many` method is not implemented by this adapter.'
        )

    def update(self, statement):
        """
        Modifies an entry in the database.
        Creates an entry if one does not exist.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `update` method is not implemented by this adapter.'
        )

    def get_random(self, **filters):
        """
        Return a random statement matching the storage filter parameters. With
        filters, selection is uniform over the results returned by ``filter``.
        The supported filters and search result limits depend on the adapter.

        Raise ``NoMatchingStatementsException`` if no statement is available,
        including when filters match no statements. This exception is a
        subclass of ``EmptyDatabaseException``.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `get_random` method is not implemented by this adapter.'
        )

    def _get_random_from_statements(self, statements):
        selected = None
        for index, statement in enumerate(statements, 1):
            if random.randrange(index) == 0:
                selected = statement

        if selected is None:
            raise self.NoMatchingStatementsException()
        return selected

    def drop(self) -> None:
        """
        Drop the database attached to a given adapter.
        """
        raise self.AdapterMethodNotImplementedError(
            'The `drop` method is not implemented by this adapter.'
        )

    def close(self) -> None:
        """
        Close any open connections or sessions.
        This method should be called when the storage adapter is no longer needed
        to properly clean up resources and avoid resource warnings.
        """
        pass

    def get_preferred_tagger(self):
        """
        Returns the tagger class preferred by this storage adapter.
        Returns None by default, meaning the default tagger will be used.

        Storage adapters should override this method to specify their
        preferred tagger based on their search capabilities.

        Available Taggers:

        - NoOpTagger: Returns text unchanged (for vector-based storage).
          No spaCy model loading (~500MB memory saved).
          Faster startup (<1 second vs 2-5 seconds).
          Use when storage handles semantic search natively.

        - PosLemmaTagger: Creates POS-lemma bigrams (default, for SQL).
          Enables pattern matching (e.g., "NOUN:cat VERB:run").
          Requires spaCy language model.
          Best for exact phrase matching.

        - LowercaseTagger: Simple lowercase transformation.
          Minimal processing overhead.
          Case-insensitive matching.

        Example - Vector Storage::

            def get_preferred_tagger(self):
                from chatterbot.tagging import NoOpTagger
                return NoOpTagger

        Example - Traditional Storage::

            def get_preferred_tagger(self):
                return None  # Use default PosLemmaTagger

        :return: Tagger class or None
        """
        return None

    def get_preferred_search_algorithm(self) -> str | None:
        """
        Returns the search algorithm name preferred by this storage adapter.
        Returns None by default, meaning the default search algorithm will be used.

        Storage adapters should override this method to specify their
        preferred search algorithm based on their capabilities.

        Available Search Algorithms:

        - 'indexed_text_search' (default):
          Uses POS-lemma indexed fields (search_text, search_in_response_to).
          Python-based Levenshtein distance comparison.
          Requires PosLemmaTagger.
          Best for: Exact pattern matching.

        - 'semantic_vector_search':
          Uses raw text with vector similarity.
          Delegates to storage.filter(search_in_response_to_contains=text).
          No tagger required (works with NoOpTagger).
          Confidence from storage adapter (cosine similarity).
          Best for: Context-aware AI responses, semantic understanding.

        - 'text_search' (fallback):
          Compares raw text without indexes.
          Slower but works with any storage.
          Uses comparison functions on all statements.

        Example - Vector Storage::

            def get_preferred_search_algorithm(self):
                return 'semantic_vector_search'

        Example - SQL Storage::

            def get_preferred_search_algorithm(self):
                return None  # Use default 'indexed_text_search'

        :return: Search algorithm name string or None
        """
        return None

    class EmptyDatabaseException(Exception):

        def __init__(self, message: str | None = None) -> None:
            default = 'The database currently contains no entries. At least one entry is expected. You may need to train your chat bot to populate your database.'
            super().__init__(message or default)

    class NoMatchingStatementsException(EmptyDatabaseException):

        def __init__(self):
            super().__init__('No statements match the requested filters.')

    class AdapterMethodNotImplementedError(NotImplementedError):
        """
        An exception to be raised when a storage adapter method has not been implemented.
        Typically this indicates that the method should be implement in a subclass.
        """
        pass
