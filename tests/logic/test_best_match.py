from chatterbot.logic import BestMatch
from chatterbot.conversation import Statement
from tests.base_case import ChatBotTestCase


class BestMatchTestCase(ChatBotTestCase):
    """
    Unit tests for the BestMatch logic adapter.
    """

    def setUp(self):
        super().setUp()
        self.adapter = BestMatch(self.chatbot)

    def test_no_data(self):
        """
        If there is no data to return, an exception should be raised.
        """
        statement = self._add_search_text(text='What is your quest?')
        response = self.adapter.process(statement)

        self.assertEqual(response.text, 'What is your quest?')
        self.assertEqual(response.confidence, 0)

    def test_no_choices(self):
        """
        Return an eligible random statement when no response candidate exists.
        """
        self._create_with_search_text(text='Random')

        statement = self._add_search_text(text='What is your quest?')
        response = self.adapter.process(statement)

        self.assertEqual(response.text, 'Random')
        self.assertEqual(response.confidence, 0)

    def test_no_known_responses(self):
        """
        Pass response filters to random fallback when no response exists.
        """
        from unittest.mock import MagicMock

        self.chatbot.storage.update = MagicMock()
        self.chatbot.storage.count = MagicMock(return_value=1)
        self.chatbot.storage.get_random = MagicMock(
            return_value=Statement(text='Random')
        )

        match = self.adapter.process(self._add_search_text(text='Blah'))

        self.assertEqual(match.confidence, 0)
        self.assertEqual(match.text, 'Random')
        self.chatbot.storage.get_random.assert_called_once_with(
            exclude_text=[], exclude_text_words=[], persona_not_startswith='bot:'
        )

    def test_random_fallback_respects_exclusions(self):
        self._create_with_search_text(text='FORBIDDEN response')
        self._create_with_search_text(text='Allowed response', conversation='wanted')
        self._create_with_search_text(text='Wrong conversation', conversation='other')
        self.adapter.excluded_words = ['forbidden']

        response = self.adapter.process(
            self._add_search_text(text='Unknown input'), {'conversation': 'wanted'}
        )

        self.assertEqual(response.text, 'Allowed response')
        self.assertEqual(response.confidence, 0)

    def test_random_fallback_no_eligible_statements_returns_input(self):
        self._create_with_search_text(text='FORBIDDEN response')
        self.adapter.excluded_words = ['forbidden']

        response = self.adapter.process(self._add_search_text(text='Unknown input'))

        self.assertEqual(response.text, 'Unknown input')
        self.assertEqual(response.confidence, 0)

    def test_selects_between_tied_responses(self):
        self._create_with_search_text(text='First', in_response_to='Hello')
        self._create_with_search_text(text='Second', in_response_to='Hello')
        self.adapter.select_response = lambda statement, candidates, storage: candidates[-1]

        response = self.adapter.process(self._add_search_text(text='Hello'))

        self.assertEqual(response.text, 'Second')
        self.assertEqual(response.confidence, 1)

    def test_combines_response_exclusions(self):
        self._create_with_search_text(text='Forbidden response', in_response_to='Hello')
        self._create_with_search_text(text='Other excluded response', in_response_to='Hello')
        self._create_with_search_text(text='Allowed response', in_response_to='Hello')
        self.adapter.excluded_words = ['forbidden']

        response = self.adapter.process(
            self._add_search_text(text='Hello'),
            {'exclude_text_words': ['other']},
        )

        self.assertEqual(response.text, 'Allowed response')

    def test_caller_persona_prefix_overrides_default(self):
        self._create_with_search_text(
            text='Excluded response', in_response_to='Hello', persona='avoid:guest'
        )
        self._create_with_search_text(
            text='Allowed response', in_response_to='Hello', persona='bot:trusted'
        )

        response = self.adapter.process(
            self._add_search_text(text='Hello'),
            {'persona_not_startswith': 'avoid:'},
        )

        self.assertEqual(response.text, 'Allowed response')

    def test_combines_recent_and_requested_response_exclusions(self):
        from unittest.mock import patch

        self._create_with_search_text(text='Repeated', in_response_to='Hello')
        self._create_with_search_text(text='Requested exclusion', in_response_to='Hello')
        self._create_with_search_text(text='Allowed', in_response_to='Hello')
        with patch('chatterbot.logic.best_match.filters.get_recent_repeated_responses', return_value=['Repeated']):
            response = self.adapter.process(
                self._add_search_text(text='Hello'),
                {'exclude_text': ['Requested exclusion']},
            )

        self.assertEqual(response.text, 'Allowed')

    def test_vector_candidates_use_selector_and_keep_their_confidence(self):
        from unittest.mock import patch
        from chatterbot.search import SemanticVectorSearch

        self.adapter.search_algorithm = SemanticVectorSearch(self.chatbot)
        self.adapter.maximum_similarity_threshold = 0.7
        self.adapter.excluded_words = ['forbidden']
        self.adapter.select_response = lambda statement, candidates, storage: candidates[-1]
        candidates = [
            Statement(text='Best', in_response_to='Hello', confidence=0.9),
            Statement(text='Selected', in_response_to='Hello', confidence=0.8),
            Statement(text='Below threshold', in_response_to='Hello', confidence=0.6),
        ]
        with patch.object(self.chatbot.storage, 'filter', side_effect=[[], candidates]) as storage_filter:
            response = self.adapter.process(
                self._add_search_text(text='Hello'),
                {'exclude_text_words': ['other'], 'tags': ['wanted']},
            )

        self.assertEqual(response.text, 'Selected')
        self.assertEqual(response.confidence, 0.8)
        parameters = storage_filter.call_args_list[1].kwargs
        self.assertEqual(parameters['exclude_text_words'], ['other', 'forbidden'])
        self.assertEqual(parameters['tags'], ['wanted'])
        self.assertEqual(parameters['search_in_response_to_contains'], 'Hello')

    def test_below_threshold_only_highest_scoring_candidates_are_selected(self):
        from unittest.mock import Mock

        self.adapter.maximum_similarity_threshold = 0.9
        self.adapter.search_algorithm = Mock()
        self.adapter.search_algorithm.find_responses.return_value = [
            Statement(text='Lower', confidence=0.5),
            Statement(text='Best', confidence=0.8),
        ]
        self.adapter.select_response = Mock(side_effect=lambda statement, candidates, storage: candidates[0])

        response = self.adapter.process(self._add_search_text(text='Hello'))

        self.assertEqual(response.text, 'Best')
        self.assertEqual([candidate.text for candidate in self.adapter.select_response.call_args.args[1]], ['Best'])

    def test_match_with_no_response(self):
        """
        A response to the input should be returned if a response is known.
        """
        self._create_with_search_text(
            text='To eat pasta.',
            in_response_to='What is your quest?'
        )

        statement = self._add_search_text(text='What is your quest?')
        response = self.adapter.process(statement)

        self.assertEqual(response.text, 'To eat pasta.')
        self.assertEqual(response.confidence, 1)

    def test_match_with_response(self):
        """
        The response to the input should be returned if a response is known.
        """
        self._create_with_search_text(
            text='To eat pasta.',
            in_response_to='What is your quest?'
        )
        self._create_with_search_text(
            text='What is your quest?'
        )

        statement = self._add_search_text(text='What is your quest?')
        response = self.adapter.process(statement)

        self.assertEqual(response.text, 'To eat pasta.')
        self.assertEqual(response.confidence, 1)

    def test_exact_response_link_precedes_normalized_text_matches(self):
        self.chatbot.storage.create(
            text='Unrelated follow-up',
            in_response_to='Different answer',
            search_text=self.chatbot.tagger.get_text_index_string('Matched answer'),
            search_in_response_to=self.chatbot.tagger.get_text_index_string('Different answer')
        )
        self._create_with_search_text(
            text='Matched answer',
            in_response_to='Known question'
        )
        self._create_with_search_text(
            text='Exact follow-up',
            in_response_to='Matched answer'
        )

        statement = self._add_search_text(text='Known question')
        response = self.adapter.process(statement)

        self.assertEqual(response.text, 'Matched answer')

    def test_excluded_words(self):
        """
        Test that the logic adapter cannot return a response containing
        any of the listed words for exclusion.
        """
        self._create_with_search_text(
            text='I like to count.'
        )
        self._create_with_search_text(
            text='Counting is dumb.',
            in_response_to='I like to count.'
        )
        self._create_with_search_text(
            text='Counting is fun!',
            in_response_to='I like to count.'
        )

        self.adapter.excluded_words = ['dumb']

        input_statement = self._add_search_text(text='I like to count.')
        response = self.adapter.process(input_statement)

        self.assertEqual(response.confidence, 1)
        self.assertEqual(response.text, 'Counting is fun!')

    def test_low_confidence(self):
        """
        Test the case that a high confidence response is not known.
        """
        statement = self._add_search_text(text='Is this a tomato?')
        match = self.adapter.process(statement)

        self.assertEqual(match.confidence, 0)
        self.assertEqual(match.text, statement.text)

    def test_low_confidence_options_list(self):
        """
        Test the case that a high confidence response is not known.
        """
        self.adapter.default_responses = [
            Statement(text='No')
        ]

        statement = self._add_search_text(text='Is this a tomato?')
        match = self.adapter.process(statement)

        self.assertEqual(match.confidence, 0)
        self.assertEqual(match.text, 'No')

    def test_text_search_algorithm(self):
        """
        Test that a close match is found when the text_search algorithm is used.
        """
        self.adapter = BestMatch(
            self.chatbot,
            search_algorithm_name='text_search'
        )

        self._create_with_search_text(
            text='I am hungry.'
        )
        self._create_with_search_text(
            text='Okay, what would you like to eat?',
            in_response_to='I am hungry.'
        )
        self._create_with_search_text(
            text='Can you help me?'
        )
        self._create_with_search_text(
            text='Sure, what seems to be the problem?',
            in_response_to='Can you help me?'
        )

        statement = Statement(text='Could you help me?')
        match = self.adapter.process(statement)

        self.assertEqual(match.confidence, 0.82)
        self.assertEqual(match.text, 'Sure, what seems to be the problem?')
