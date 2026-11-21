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
        The excluded_words parameter allows a list of words to be set that will
        prevent the logic adapter from returning statements that have text
        containing any of those words. This can be useful for preventing your
        chat bot from saying swears when it is being demonstrated in front of
        an audience.
        Defaults to None
    :type excluded_words: list
    """

    def __init__(self, chatbot: 'ChatBot', **kwargs):
        super().__init__(chatbot, **kwargs)

        self.excluded_words = kwargs.get('excluded_words')

    def process(self, input_statement: Statement, additional_response_selection_parameters=None) -> Statement:

        # Get all statements that have a response text similar to the input statement
        if self.search_algorithm.name == 'semantic_vector_search':
            search_parameters = dict(additional_response_selection_parameters or {})
            search_parameters['exclude_text_words'] = list(search_parameters.get('exclude_text_words') or []) + list(self.excluded_words or [])
            search_results = self.search_algorithm.search(input_statement, **search_parameters)
        else:
            search_results = self.search_algorithm.search(input_statement)

        # Use the input statement as the closest match if no other results are found
        input_statement.confidence = 0  # Use 0 confidence when no other results are found
        closest_match = input_statement

        # Search for the closest match to the input statement
        for result in search_results:
            closest_match = result

            # Stop searching if a match that is close enough is found
            if result.confidence >= self.maximum_similarity_threshold:
                break

        self.chatbot.logger.info('Selecting "{}" as a response to "{}" with a confidence of {}'.format(
            closest_match.text, input_statement.text, closest_match.confidence
        ))

        # Semantic vector search vs indexed text search have different architectures:
        #
        # For SQL with indexed text search:
        #   - Phase 1 finds a match based on string similarity (Levenshtein distance)
        #   - Phase 2 finds variations of that match to get diverse responses
        #   - This makes sense because you might have multiple instances of similar statements
        #     learned from different conversations that provide different response options
        #
        # For Redis with semantic vectors:
        #   - Phase 1 finds semantically similar responses using vector embeddings
        #   - The semantic similarity already captures the "closeness" we want
        #   - Phase 2 would be redundant - we already have the best semantic match
        #   - The vector search inherently considers the entire semantic space, not just
        #     exact string matches, so additional variation searching is unnecessary
        #
        # NOTE: This difference of functionality may need to be modified in the future
        # if the redis adapter is determined to benefit from a Phase 2 style response
        # selection. The main symptom that would drive such a change would be low
        # quality or repetitive responses when using semantic vector search.
        #
        # Therefore, semantic vector search returns the Phase 1 result directly.
        if self.search_algorithm.name == 'semantic_vector_search':
            if closest_match.confidence > 0:
                response = closest_match
                self.chatbot.logger.info('Using semantic search result directly: "{}"'.format(response.text))
            elif self.default_responses:
                response = self.get_default_response(input_statement)
            else:
                response = input_statement
        else:
            # For other search algorithms (indexed_text_search, text_search),
            # we need to find responses to the closest match
            recent_repeated_responses = filters.get_recent_repeated_responses(
                self.chatbot,
                input_statement.conversation
            )

            for index, recent_repeated_response in enumerate(recent_repeated_responses):
                self.chatbot.logger.info('{}. Excluding recent repeated response of "{}"'.format(
                    index, recent_repeated_response
                ))

            response_selection_parameters = {
                'search_text': closest_match.search_text,
                'persona_not_startswith': 'bot:',
                'exclude_text': recent_repeated_responses,
                'exclude_text_words': self.excluded_words
            }

            alternate_response_selection_parameters = {
                'search_in_response_to': input_statement.search_text or self.chatbot.tagger.get_text_index_string(
                    input_statement.text
                ),
                'persona_not_startswith': 'bot:',
                'exclude_text': recent_repeated_responses,
                'exclude_text_words': self.excluded_words
            }

            if additional_response_selection_parameters:
                response_selection_parameters.update(
                    additional_response_selection_parameters
                )
                alternate_response_selection_parameters.update(
                    additional_response_selection_parameters
                )

            exact_response_selection_parameters = dict(response_selection_parameters)
            exact_response_selection_parameters.pop('search_text', None)
            exact_response_selection_parameters['in_response_to'] = (
                closest_match.in_response_to or input_statement.text
            )

            response_list = list(self.chatbot.storage.filter(**exact_response_selection_parameters))

            if not response_list:
                # Fall back to indexed text to support normalized variations.
                response_list = list(self.chatbot.storage.filter(**response_selection_parameters))

            if response_list:
                response = self.select_response(
                    input_statement,
                    response_list,
                    self.chatbot.storage
                )

                response.confidence = closest_match.confidence
                self.chatbot.logger.info('Selecting "{}" from {} optimal responses.'.format(
                    response.text,
                    len(response_list)
                ))
            else:
                '''
                The case where there was no responses returned for the selected match
                but a value exists for the statement the match is in response to.
                '''
                self.chatbot.logger.info('No responses found. Generating alternate response list.')

                alternate_response_list = list(self.chatbot.storage.filter(
                    **alternate_response_selection_parameters
                ))

                if alternate_response_list:
                    response = self.select_response(
                        input_statement,
                        alternate_response_list,
                        self.chatbot.storage
                    )

                    response.confidence = closest_match.confidence
                    self.chatbot.logger.info('Selected alternative response "{}" from {} options'.format(
                        response.text,
                        len(alternate_response_list)
                    ))
                else:
                    response = self.get_default_response(input_statement)
                    self.chatbot.logger.info('Using "%s" as a default response.', response.text)

        return response
