from unittest import TestCase
from chatterbot.conversation import Statement
from chatterbot.storage.redis import RedisVectorStorageAdapter
from tests.storage.filtered_random_cases import FilteredRandomCases


class RedisStorageAdapterUnitTests(TestCase):

    def test_init_rejects_invalid_index_names(self):
        invalid_names = ('', None, 1)
        for index_name in invalid_names:
            with self.subTest(index_name=index_name):
                with self.assertRaisesRegex(ValueError, 'index_name'):
                    RedisVectorStorageAdapter(index_name=index_name)

    def test_init_accepts_colons_and_glob_characters_in_index_name(self):
        import sys
        from types import ModuleType
        from unittest.mock import Mock, patch

        index_name = 'tenant:assistant*?[]\\'
        vectorstores = ModuleType('chatterbot.vectorstores')
        setattr(vectorstores, 'RedisVectorStore', Mock())
        langchain_redis = ModuleType('langchain_redis')
        setattr(langchain_redis, 'RedisConfig', Mock())
        langchain_huggingface = ModuleType('langchain_huggingface')
        setattr(langchain_huggingface, 'HuggingFaceEmbeddings', Mock())

        with patch.dict(sys.modules, {
            'chatterbot.vectorstores': vectorstores,
            'langchain_redis': langchain_redis,
            'langchain_huggingface': langchain_huggingface,
        }):
            RedisVectorStorageAdapter(index_name=index_name)

        self.assertEqual(langchain_redis.RedisConfig.call_args.kwargs['index_name'], index_name)

    def test_count_and_random_escape_index_name_for_scan(self):
        from unittest.mock import Mock

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()
        index_name = 'tenant:assistant*?[]\\'
        adapter.vector_store.config.index_name = index_name
        client = Mock()
        adapter.vector_store.index.client = client
        pattern = r'tenant:assistant\*\?\[]\\:*'

        client.scan_iter.return_value = [b'key-1', b'key-2']
        self.assertEqual(adapter.count(), 2)
        client.scan_iter.assert_called_once_with(pattern)

        client.scan_iter.reset_mock()
        client.scan_iter.return_value = []
        with self.assertRaises(adapter.NoMatchingStatementsException):
            adapter.get_random()
        client.scan_iter.assert_called_once_with(pattern)

    def test_update_strips_the_configured_prefix(self):
        from unittest.mock import Mock, patch

        class FakeDocument:
            def __init__(self, *, page_content, metadata):
                self.page_content = page_content
                self.metadata = metadata

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()
        adapter.vector_store.config.key_prefix = 'tenant:assistant'

        with patch.object(adapter, 'get_statement_model', return_value=FakeDocument):
            adapter.update(Statement(text='Updated', id='tenant:assistant:statement'))

        adapter.vector_store.delete.assert_called_once_with(ids=['statement'])
        self.assertEqual(
            adapter.vector_store.add_texts.call_args.kwargs['keys'],
            ['statement'],
        )

    def test_filtered_random_reads_past_first_batch(self):
        from unittest.mock import Mock

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()
        excluded = [Statement(text='Forbidden') for _ in range(2)]
        allowed = Statement(text='Allowed')
        adapter.vector_store.query_search.side_effect = [excluded, [allowed]]
        adapter.model_to_object = lambda document: document

        result = adapter.get_random(exclude_text_words=['forbidden'], page_size=2)

        self.assertEqual(result.text, 'Allowed')
        self.assertEqual(adapter.vector_store.query_search.call_count, 2)

    def test_filtered_random_rejects_unsupported_filters(self):
        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)

        with self.assertRaises(ValueError):
            adapter.get_random(unknown_constraint='value')

    def test_drop_clears_index_without_dropping_it(self):
        from unittest.mock import Mock

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()

        adapter.drop()

        adapter.vector_store.index.clear.assert_called_once_with()

    def test_create_preserves_created_at(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()
        stored_metadata = []
        adapter.vector_store.add_texts.side_effect = lambda texts, metadata: (
            stored_metadata.append(metadata[0].copy()) or ['chatterbot:statement']
        )
        created_at = datetime(2020, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

        statement = adapter.create(text='Hello', created_at=created_at)

        self.assertEqual(statement.created_at, created_at)
        self.assertEqual(
            stored_metadata[0]['created_at'],
            created_at.timestamp(),
        )

    def test_create_preserves_epoch_timestamp(self):
        from datetime import datetime, timezone
        from unittest.mock import Mock

        adapter = RedisVectorStorageAdapter.__new__(RedisVectorStorageAdapter)
        adapter.vector_store = Mock()
        adapter.vector_store.add_texts.return_value = ['statement']

        statement = adapter.create(text='Hello', created_at=0)

        self.assertEqual(statement.created_at, datetime(1970, 1, 1, tzinfo=timezone.utc))

    def test_query_search_does_not_depend_on_parent_document_helper(self):
        from types import SimpleNamespace
        from typing import cast
        from unittest.mock import MagicMock, Mock, patch

        from langchain_redis import RedisConfig
        from chatterbot.vectorstores import RedisVectorStore

        vector_store = object.__new__(RedisVectorStore)
        vector_store.config = cast(
            RedisConfig,
            SimpleNamespace(
                content_field='text',
                embedding_field='vector',
                id_field='id',
            ),
        )
        vector_store._index = MagicMock()
        parent_helper = Mock(side_effect=AssertionError('parent helper must not run'))
        setattr(vector_store, '_prepare_docs_full', parent_helper)
        vector_store._index.schema.fields = {}
        vector_store._index.query.return_value = [{'id': 'statement-1'}]
        vector_store._index.client.pipeline.return_value.__enter__.return_value.execute.return_value = [
            {
                'id': 'statement-1',
                'text': 'Hello',
                'in_response_to': 'Hi',
                'vector': b'embedding',
            }
        ]

        with patch('chatterbot.vectorstores.FilterQuery'), patch(
            'chatterbot.vectorstores.convert_bytes',
            side_effect=lambda documents: documents,
        ):
            documents = vector_store.query_search()

        parent_helper.assert_not_called()
        self.assertEqual(len(documents), 1)
        self.assertEqual(documents[0].id, 'statement-1')
        self.assertEqual(documents[0].page_content, 'Hello')
        self.assertEqual(
            documents[0].metadata,
            {'id': 'statement-1', 'in_response_to': 'Hi'},
        )


class RedisStorageAdapterTestCase(TestCase):

    @classmethod
    def setUpClass(cls):
        """
        Instantiate the adapter before any tests in the test case run.
        """
        from uuid import uuid4

        cls.adapter = RedisVectorStorageAdapter(
            database_uri='redis://localhost:6379/0',
            index_name='chatterbot_test_' + uuid4().hex,
        )

    @classmethod
    def tearDownClass(cls):
        cls.adapter.vector_store.index.delete(drop=True)
        cls.adapter.close()

    def tearDown(self):
        """
        Drop the tables in the database after each test is run.
        """
        self.adapter.drop()


class RedisStorageAdapterTests(FilteredRandomCases, RedisStorageAdapterTestCase):

    def test_random_ignores_unrelated_keys(self):
        from typing import Any, cast
        from unittest.mock import patch
        from uuid import uuid4

        self.adapter.create(text='Known statement')
        client = cast(Any, self.adapter.vector_store.index.client)
        unrelated_key = f'unrelated:{uuid4().hex}'
        client.hset(unrelated_key, mapping={'text': 'Unrelated statement'})

        try:
            with patch.object(client, 'scan_iter', wraps=client.scan_iter) as scan_iter:
                random_statement = self.adapter.get_random()
            scan_iter.assert_called_once_with(
                f'{self.adapter.vector_store.config.index_name}:*'
            )
        finally:
            client.delete(unrelated_key)

        self.assertEqual(random_statement.text, 'Known statement')

    def test_remove_by_text(self):
        self.adapter.create(text='Remove me')
        self.adapter.remove('Remove me')
        self.assertEqual(self.adapter.count(), 0)

    def test_count_returns_zero(self):
        """
        The count method should return a value of 0
        when nothing has been saved to the database.
        """
        self.assertEqual(self.adapter.count(), 0)

    def test_count_returns_value(self):
        """
        The count method should return a value of 1
        when one item has been saved to the database.
        """
        self.adapter.create(text='Test statement')
        self.assertEqual(self.adapter.count(), 1)

    def test_filter_text_statement_not_found(self):
        """
        Test that an empty list is returned by the filter method
        when a matching statement is not found.
        """
        results = list(self.adapter.filter(text='Non-existent'))
        self.assertEqual(len(results), 0)

    def test_filter_text_statement_found(self):
        """
        Test that a matching statement is returned
        when it exists in the database.
        """
        text = 'New statement'

        self.adapter.create(text=text)
        results = self.adapter.filter(text=text)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, text)

    def test_update_adds_new_statement(self):
        statement = Statement(text='New statement')
        self.adapter.update(statement)

        results = list(self.adapter.filter(text='New statement'))
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, statement.text)

    def test_update_modifies_existing_statement(self):
        statement = self.adapter.create(text='New statement')

        # Check the initial values
        results = list(self.adapter.filter(text=statement.text))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].in_response_to, None)

        # Update the statement value
        statement.in_response_to = 'New response'
        self.adapter.update(statement)

        # Check that the values have changed
        results = list(self.adapter.filter(text=statement.text))

        self.assertEqual(len(results), 1, msg=[(
            result.id, result.text, result.in_response_to) for result in results
        ])
        self.assertEqual(results[0].in_response_to, 'New response')

    def test_get_random_returns_statement(self):
        self.adapter.create(text='New statement')

        random_statement = self.adapter.get_random()
        self.assertEqual(random_statement.text, 'New statement')

    def test_get_random_no_data(self):
        from chatterbot.storage import StorageAdapter

        with self.assertRaises(StorageAdapter.NoMatchingStatementsException):
            self.adapter.get_random()

    def test_remove(self):
        text = 'Sometimes you have to run before you can walk.'
        statement = self.adapter.create(text=text)

        self.adapter.remove(statement)

        results = self.adapter.filter(text=text)

        self.assertEqual(list(results), [])
        self.assertEqual(self.adapter.count(), 0)


class RedisStorageAdapterFilterTests(RedisStorageAdapterTestCase):

    def test_filter_in_response_to_none_excludes_responses(self):
        self.adapter.create(text='First')
        self.adapter.create(text='Second', in_response_to='First')
        self.assertEqual([item.text for item in self.adapter.filter(in_response_to=None)], ['First'])

    def test_filter_text_is_exact(self):
        self.adapter.create(text='Hello there')
        self.adapter.create(text='Hello there friend')
        self.assertEqual([item.text for item in self.adapter.filter(text='Hello there')], ['Hello there'])

    def test_filter_search_fields_are_exact(self):
        self.adapter.create(text='Hello', in_response_to='Question')
        self.adapter.create(text='Other', in_response_to='Another question')

        self.assertEqual([item.text for item in self.adapter.filter(search_text='Hello')], ['Hello'])
        self.assertEqual([item.text for item in self.adapter.filter(search_in_response_to='Question')], ['Hello'])
        statement = self.adapter.filter(text='Hello')[0]
        self.assertEqual(statement.search_text, 'Hello')
        self.assertEqual(statement.search_in_response_to, 'Question')

    def test_exact_filter_reads_past_first_page(self):
        from datetime import datetime, timedelta, timezone

        created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
        for offset, text in enumerate(['First', 'Second', 'Third']):
            self.adapter.create(text=text, created_at=created_at + timedelta(seconds=offset))

        results = self.adapter.filter(text='Third', order_by=['created_at'], page_size=1)
        self.assertEqual([result.text for result in results], ['Third'])

    def test_filter_text_no_matches(self):
        self.adapter.create(
            text='Testing...',
            in_response_to='Why are you counting?'
        )
        results = list(self.adapter.filter(text='Howdy'))

        # No results will be returned because the text not an close enough match
        self.assertEqual(len(results), 0)

    def test_filter_in_response_to_no_matches(self):
        self.adapter.create(
            text='Testing...',
            in_response_to='Why are you counting?'
        )

        results = list(self.adapter.filter(in_response_to='Maybe'))

        self.assertEqual(len(results), 0)

    def test_filter_equal_results(self):
        statement1 = Statement(
            text='Testing...',
            in_response_to=None
        )
        statement2 = Statement(
            text='Testing one, two, three.',
            in_response_to=None
        )
        self.adapter.update(statement1)
        self.adapter.update(statement2)

        results = list(self.adapter.filter(in_response_to=None))

        results_text = [
            result.text for result in results
        ]

        self.assertEqual(len(results), 2)
        self.assertIn(statement1.text, results_text)
        self.assertIn(statement2.text, results_text)

    def test_filter_no_parameters(self):
        """
        If no parameters are passed to the filter,
        then all statements should be returned.
        """
        self.adapter.create(text='Testing...')
        self.adapter.create(text='Testing one, two, three.')

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)

    def test_filter_by_tag(self):
        self.adapter.create(text='Hello!', tags=['greeting', 'salutation'])
        self.adapter.create(text='Hi everyone!', tags=['greeting', 'exclamation'])
        self.adapter.create(text='The air contains Oxygen.', tags=['fact'])

        results = self.adapter.filter(tags=['greeting'])

        results_text_list = [statement.text for statement in results]

        self.assertEqual(len(results_text_list), 2)
        self.assertIn('Hello!', results_text_list)
        self.assertIn('Hi everyone!', results_text_list)

    def test_filter_by_tags(self):
        self.adapter.create(text='Hello!', tags=['greeting', 'salutation'])
        self.adapter.create(text='Hi everyone!', tags=['greeting', 'exclamation'])
        self.adapter.create(text='The air contains Oxygen.', tags=['fact'])

        results = self.adapter.filter(
            tags=['exclamation', 'fact']
        )

        results_text_list = [statement.text for statement in results]

        self.assertEqual(len(results_text_list), 2)
        self.assertIn('Hi everyone!', results_text_list)
        self.assertIn('The air contains Oxygen.', results_text_list)

    def test_filter_page_size(self):
        self.adapter.create(text='A')
        self.adapter.create(text='B')
        self.adapter.create(text='C')

        results = self.adapter.filter(page_size=2)

        results_text_list = [statement.text for statement in results]

        # Check that page_size limit is respected
        self.assertEqual(len(results_text_list), 2)
        # Verify all returned results are from the created set (order may vary)
        for text in results_text_list:
            self.assertIn(text, ['A', 'B', 'C'])

    def test_exclude_text(self):
        self.adapter.create(text='Hello!')
        self.adapter.create(text='Hi everyone!')

        results = list(self.adapter.filter(
            exclude_text=[
                'Hello!'
            ]
        ))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'Hi everyone!')

    def test_exclude_text_words(self):
        self.adapter.create(text='This is a good example.')
        self.adapter.create(text='This is a bad example.')
        self.adapter.create(text='This is a worse example.')

        results = list(self.adapter.filter(
            exclude_text_words=[
                'bad', 'worse'
            ]
        ))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'This is a good example.')

    def test_persona_not_startswith(self):
        self.adapter.create(text='Hello!', persona='bot:tester')
        self.adapter.create(text='Hi everyone!', persona='user:person')

        results = list(self.adapter.filter(
            persona_not_startswith='bot:'
        ))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'Hi everyone!')

    def test_search_in_response_to_contains(self):
        self.adapter.create(text='A', in_response_to='hello all')
        self.adapter.create(text='B', in_response_to='hi everyone')

        results = list(self.adapter.filter(
            search_in_response_to_contains='everyone',
            page_size=1
        ))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'B')
        self.assertEqual(results[0].in_response_to, 'hi everyone')

    def test_search_in_response_to_contains_multiple_matches(self):
        self.adapter.create(text='A', in_response_to='hello all')
        self.adapter.create(text='B', in_response_to='hi everyone')

        results = list(self.adapter.filter(
            search_in_response_to_contains='hello everyone'
        ))

        self.assertEqual(len(results), 2)


class RedisOrderingTests(RedisStorageAdapterTestCase):
    """
    Test cases for the ordering of sets of statements.
    """

    def test_order_by_text(self):
        statement_a = Statement(text='A is the first letter of the alphabet.')
        statement_b = Statement(text='B is the second letter of the alphabet.')

        self.adapter.update(statement_b)
        self.adapter.update(statement_a)

        results = list(self.adapter.filter(order_by=['text']))

        self.assertEqual(len(results), 2)
        self.assertEqual(statement_a.text, results[0].text)
        self.assertEqual(statement_b.text, results[1].text)


class RedisChatBotIntegrationTests(RedisStorageAdapterTestCase):

    def test_filtered_random_fallback_uses_redis_constraints(self):
        from unittest.mock import patch
        from chatterbot import ChatBot

        bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
            read_only=True,
            excluded_words=['forbidden'],
        )
        self.addCleanup(bot.storage.close)
        bot.storage.create(text='FORBIDDEN response', tags=['wanted'])
        bot.storage.create(text='Wrong tag', tags=['other'])
        bot.storage.create(text='Allowed response', tags=['wanted'])

        with patch.object(bot.logic_adapters[0].search_algorithm, 'find_responses', return_value=[]):
            response = bot.get_response('Hello', additional_response_selection_parameters={'tags': ['wanted']})

        self.assertEqual(response.text, 'Allowed response')
        self.assertEqual(response.confidence, 0)

    def test_semantic_search_respects_response_filters(self):
        from chatterbot import ChatBot

        bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
            read_only=True,
            excluded_words=['forbidden'],
        )
        self.addCleanup(bot.storage.close)
        bot.storage.create(text='forbidden response', in_response_to='Hello', tags=['wanted'])
        bot.storage.create(text='unwanted response', in_response_to='Hello', tags=['unwanted'])
        bot.storage.create(text='allowed response', in_response_to='Hello', tags=['wanted'])

        response = bot.get_response('Hello', additional_response_selection_parameters={'tags': ['wanted']})

        self.assertEqual(response.text, 'allowed response')

    def test_semantic_search_does_not_fall_back_to_excluded_record(self):
        from chatterbot import ChatBot

        bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
            read_only=True,
            excluded_words=['forbidden'],
        )
        self.addCleanup(bot.storage.close)
        bot.storage.create(text='forbidden response', in_response_to='Hello')

        self.assertEqual(bot.get_response('Hello').text, 'Hello')

    def test_trained_chatbot_persists_conversation(self):
        from chatterbot import ChatBot
        from chatterbot.trainers import ListTrainer

        bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
        )
        self.addCleanup(bot.storage.close)
        ListTrainer(bot, show_training_progress=False).train(['Hello', 'Hello back'])

        response = bot.get_response('Hello', conversation='integration')

        self.assertEqual(response.text, 'Hello back')
        self.assertGreater(response.confidence, 0.99)
        self.assertEqual(bot.get_latest_response('integration').text, 'Hello back')
        self.assertEqual(self.adapter.count(), 4)

        second_bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
            read_only=True,
        )
        self.addCleanup(second_bot.storage.close)
        self.assertEqual(second_bot.get_response('Hello').text, 'Hello back')

    def test_latest_response_after_multiple_turns(self):
        from chatterbot import ChatBot

        bot = ChatBot(
            'Redis integration test',
            storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
            index_name=self.adapter.vector_store.config.index_name,
        )
        self.addCleanup(bot.storage.close)
        bot.storage.create(text='Hello back', in_response_to='Hello')

        for _ in range(4):
            response = bot.get_response('Hello', conversation='multiple-turns')

        self.assertEqual(bot.get_latest_response('multiple-turns').text, response.text)
        self.assertEqual(len(bot.storage.filter(conversation='multiple-turns')), 8)

    def test_order_by_created_at(self):
        from datetime import datetime, timedelta

        today = datetime.now()
        yesterday = datetime.now() - timedelta(days=1)

        statement_a = Statement(
            text='A is the first letter of the alphabet.',
            created_at=yesterday
        )
        statement_b = Statement(
            text='B is the second letter of the alphabet.',
            created_at=today
        )

        self.adapter.update(statement_b)
        self.adapter.update(statement_a)

        results = list(self.adapter.filter(order_by=['created_at']))

        self.assertEqual(len(results), 2)
        self.assertEqual(statement_a.text, results[0].text)
        self.assertEqual(statement_b.text, results[1].text)


class StorageAdapterCreateTests(RedisStorageAdapterTestCase):
    """
    Tests for the create function of the storage adapter.
    """

    def test_create_text(self):
        self.adapter.create(text='testing')

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'testing')

    def test_create_tags(self):
        self.adapter.create(text='testing', tags=['a', 'b'])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertIn('a', results[0].get_tags())
        self.assertIn('b', results[0].get_tags())

    def test_create_duplicate_tags(self):
        """
        The storage adapter should not create a statement with tags
        that are duplicates.
        """
        self.adapter.create(text='testing', tags=['ab', 'ab'])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(len(results[0].get_tags()), 1, msg=results[0].get_tags())
        self.assertEqual(results[0].get_tags(), ['ab'])

    def test_create_many_text(self):
        self.adapter.create_many([
            Statement(text='A'),
            Statement(text='B')
        ])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)
        results_text = [r.text for r in results]
        self.assertIn('A', results_text)
        self.assertIn('B', results_text)

    def test_create_many_tags(self):
        self.adapter.create_many([
            Statement(text='A', tags=['first', 'letter']),
            Statement(text='B', tags=['second', 'letter'])
        ])
        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)

        # Find which result is which (order may vary)
        result_a = next((r for r in results if r.text == 'A'), None)
        result_b = next((r for r in results if r.text == 'B'), None)

        self.assertIsNotNone(result_a, "Statement with text 'A' not found")
        self.assertIsNotNone(result_b, "Statement with text 'B' not found")

        self.assertIn('letter', result_a.get_tags())
        self.assertIn('first', result_a.get_tags())
        self.assertIn('letter', result_b.get_tags())
        self.assertIn('second', result_b.get_tags())

    def test_create_many_duplicate_tags(self):
        """
        The storage adapter should not create a statement with tags
        that are duplicates.
        """
        self.adapter.create_many([
            Statement(text='testing', tags=['ab', 'ab'])
        ])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(len(results[0].get_tags()), 1)
        self.assertEqual(results[0].get_tags(), ['ab'])


class StorageAdapterUpdateTests(RedisStorageAdapterTestCase):
    """
    Tests for the update function of the storage adapter.
    """

    def test_update_adds_tags(self):
        statement = self.adapter.create(text='Testing')
        statement.add_tags('a', 'b')
        self.adapter.update(statement)

        statements = list(self.adapter.filter())

        self.assertEqual(len(statements), 1)
        self.assertIn('a', statements[0].get_tags())
        self.assertIn('b', statements[0].get_tags())

    def test_update_duplicate_tags(self):
        """
        The storage adapter should not update a statement with tags
        that are duplicates.
        """
        statement = self.adapter.create(text='Testing', tags=['ab'])
        statement.add_tags('ab')
        self.adapter.update(statement)

        statements = list(self.adapter.filter())

        self.assertEqual(len(statements), 1)
        self.assertEqual(len(statements[0].get_tags()), 1)
        self.assertEqual(statements[0].get_tags(), ['ab'])
