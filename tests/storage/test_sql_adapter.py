from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from sqlalchemy.exc import IntegrityError

from chatterbot.conversation import Statement
from chatterbot.ext.sqlalchemy_app.models import Tag
from chatterbot.storage.sql_storage import SQLStorageAdapter
from tests.storage.filtered_random_cases import FilteredRandomCases


class SQLStorageAdapterTestCase(TestCase):

    @classmethod
    def setUpClass(cls):
        """
        Instantiate the adapter before any tests in the test case run.
        """
        cls.adapter = SQLStorageAdapter(database_uri=None, raise_on_missing_search_text=False)

    @classmethod
    def tearDownClass(cls):
        """
        Close the adapter connection after all tests are run.
        """
        cls.adapter.close()

    def tearDown(self):
        """
        Drop the tables in the database after each test is run.
        """
        self.adapter.drop()


class SQLStorageAdapterTests(FilteredRandomCases, SQLStorageAdapterTestCase):

    def test_set_database_uri_none(self):
        adapter = SQLStorageAdapter(database_uri=None)
        self.assertEqual(adapter.database_uri, 'sqlite://')
        adapter.close()

    def test_set_database_uri(self):
        adapter = SQLStorageAdapter(database_uri='sqlite:///db.sqlite3')
        self.assertEqual(adapter.database_uri, 'sqlite:///db.sqlite3')
        adapter.close()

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
        self.adapter.create(text="Test statement")
        self.assertEqual(self.adapter.count(), 1)

    def test_filter_text_statement_not_found(self):
        """
        Test that None is returned by the find method
        when a matching statement is not found.
        """
        results = list(self.adapter.filter(text="Non-existent"))
        self.assertEqual(len(results), 0)

    def test_filter_text_statement_found(self):
        """
        Test that a matching statement is returned
        when it exists in the database.
        """
        text = "New statement"
        self.adapter.create(text=text)
        results = list(self.adapter.filter(text=text))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, text)

    def test_update_adds_new_statement(self):
        statement = Statement(text="New statement")
        self.adapter.update(statement)

        results = list(self.adapter.filter(text="New statement"))
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, statement.text)

    def test_update_modifies_existing_statement(self):
        statement = Statement(text="New statement")
        self.adapter.update(statement)

        # Check the initial values
        results = list(self.adapter.filter(text=statement.text))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].in_response_to, None)

        # Update the statement value
        statement.in_response_to = "New response"
        self.adapter.update(statement)

        # Check that the values have changed
        results = list(self.adapter.filter(text=statement.text))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].in_response_to, "New response")

    def test_get_random_returns_statement(self):
        self.adapter.create(text="New statement")

        random_statement = self.adapter.get_random()
        self.assertEqual(random_statement.text, "New statement")

    def test_get_random_no_data(self):
        from chatterbot.storage import StorageAdapter

        with self.assertRaises(StorageAdapter.NoMatchingStatementsException):
            self.adapter.get_random()

    def test_created_statement_can_save(self):
        statement = self.adapter.create(text='Initial statement')
        self._assert_statement_can_save(statement)

    def test_filtered_statement_can_save(self):
        self.adapter.create(text='Initial statement')
        statement, = self.adapter.filter(text='Initial statement')
        self._assert_statement_can_save(statement)

    def test_random_statement_can_save(self):
        self.adapter.create(text='Initial statement')
        statement = self.adapter.get_random()
        self._assert_statement_can_save(statement)

    def _assert_statement_can_save(self, statement):
        statement.in_response_to = 'Updated response'
        statement.save()

        stored, = self.adapter.filter(id=statement.id)
        self.assertEqual(stored.in_response_to, 'Updated response')
        self.assertEqual(self.adapter.count(), 1)
        self.assertIs(statement.storage, self.adapter)

    def test_remove(self):
        text = "Sometimes you have to run before you can walk."
        self.adapter.create(text=text)
        self.adapter.remove(text)
        results = self.adapter.filter(text=text)

        self.assertEqual(list(results), [])

    def test_remove_missing_text_leaves_other_statements(self):
        statement = self.adapter.create(text='Keep this statement')

        self.adapter.remove('Missing statement')

        remaining, = self.adapter.filter()
        self.assertEqual(remaining.id, statement.id)

    def test_remove_all_matching_statements_and_tag_associations(self):
        from chatterbot.ext.sqlalchemy_app.models import tag_association_table

        self.adapter.create(text='Hello', in_response_to='Question one', tags=['shared', 'first'])
        self.adapter.create(text='Hello', in_response_to='Question two', tags=['shared', 'second'])
        remaining = self.adapter.create(text='Keep this statement', tags=['shared'])

        self.adapter.remove('Hello')

        self.assertEqual(list(self.adapter.filter(text='Hello')), [])
        self.assertEqual(self.adapter.count(), 1)
        stored, = self.adapter.filter(id=remaining.id)
        self.assertEqual(stored.get_tags(), ['shared'])
        session = self.adapter.Session()
        try:
            associations = session.execute(tag_association_table.select()).all()
            self.assertEqual([row.statement_id for row in associations], [remaining.id])
        finally:
            session.close()


class SQLStorageAdapterFilterTests(SQLStorageAdapterTestCase):

    def test_filter_text_no_matches(self):
        self.adapter.create(
            text='Testing...',
            in_response_to='Why are you counting?'
        )
        results = list(self.adapter.filter(text="Howdy"))

        self.assertEqual(len(results), 0)

    def test_filter_in_response_to_no_matches(self):
        self.adapter.create(
            text='Testing...',
            in_response_to='Why are you counting?'
        )

        results = list(self.adapter.filter(in_response_to="Maybe"))

        self.assertEqual(len(results), 0)

    def test_filter_equal_results(self):
        statement1 = Statement(
            text="Testing...",
            in_response_to=None
        )
        statement2 = Statement(
            text="Testing one, two, three.",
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
        self.adapter.create(text="Testing...")
        self.adapter.create(text="Testing one, two, three.")

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)

    def test_filter_by_tag(self):
        self.adapter.create(text="Hello!", tags=["greeting", "salutation"])
        self.adapter.create(text="Hi everyone!", tags=["greeting", "exclamation"])
        self.adapter.create(text="The air contains Oxygen.", tags=["fact"])

        results = self.adapter.filter(tags=["greeting"])

        results_text_list = [statement.text for statement in results]

        self.assertEqual(len(results_text_list), 2)
        self.assertIn("Hello!", results_text_list)
        self.assertIn("Hi everyone!", results_text_list)

    def test_filter_by_tags(self):
        self.adapter.create(text="Hello!", tags=["greeting", "salutation"])
        self.adapter.create(text="Hi everyone!", tags=["greeting", "exclamation"])
        self.adapter.create(text="The air contains Oxygen.", tags=["fact"])

        results = self.adapter.filter(
            tags=["exclamation", "fact"]
        )

        results_text_list = [statement.text for statement in results]

        self.assertEqual(len(results_text_list), 2)
        self.assertIn("Hi everyone!", results_text_list)
        self.assertIn("The air contains Oxygen.", results_text_list)

    def test_filter_page_size(self):
        self.adapter.create(text='A')
        self.adapter.create(text='B')
        self.adapter.create(text='C')

        results = self.adapter.filter(page_size=2)

        results_text_list = [statement.text for statement in results]

        self.assertEqual(len(results_text_list), 3)
        self.assertIn('A', results_text_list)
        self.assertIn('B', results_text_list)
        self.assertIn('C', results_text_list)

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

    def test_search_text_contains(self):
        self.adapter.create(text='Hello!', search_text='hello exclamation')
        self.adapter.create(text='Hi everyone!', search_text='hi everyone')

        results = list(self.adapter.filter(
            search_text_contains='everyone'
        ))

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'Hi everyone!')

    def test_search_text_contains_multiple_matches(self):
        self.adapter.create(text='Hello!', search_text='hello exclamation')
        self.adapter.create(text='Hi everyone!', search_text='hi everyone')

        results = list(self.adapter.filter(
            search_text_contains='hello everyone'
        ))

        self.assertEqual(len(results), 2)

    def test_search_filters_match_literal_wildcard_characters(self):
        for field in ('search_text', 'search_in_response_to'):
            for literal, other in (
                ('20%', '200'),
                ('field_name', 'fieldXname'),
                ('path/_part', 'path/xpart'),
            ):
                with self.subTest(field=field, literal=literal):
                    self.adapter.drop()
                    self.adapter.create(text='Literal', **{field: literal})
                    self.adapter.create(text='Other', **{field: other})

                    results = list(self.adapter.filter(**{
                        field + '_contains': literal
                    }))

                    self.assertEqual([item.text for item in results], ['Literal'])

    def test_exclusions_match_literal_wildcard_characters(self):
        for literal, other in (
            ('20%', '200'),
            ('field_name', 'fieldXname'),
            ('path/_part', 'path/xpart'),
        ):
            with self.subTest(literal=literal):
                self.adapter.drop()
                self.adapter.create(text='Contains ' + literal)
                self.adapter.create(text='Contains ' + other)

                results = list(self.adapter.filter(exclude_text_words=[literal]))

                self.assertEqual([item.text for item in results], ['Contains ' + other])

    def test_exclusions_remain_case_insensitive_and_match_any_word(self):
        self.adapter.create(text='MODEL_A is unavailable')
        self.adapter.create(text='An ALTERNATIVE is unavailable')
        self.adapter.create(text='modelXa is available')

        results = list(self.adapter.filter(
            exclude_text_words=['model_a', 'alternative']
        ))

        self.assertEqual([item.text for item in results], ['modelXa is available'])

    def test_search_filters_still_match_any_term(self):
        for field in ('search_text', 'search_in_response_to'):
            with self.subTest(field=field):
                self.adapter.drop()
                self.adapter.create(text='First', **{field: 'known_value'})
                self.adapter.create(text='Second', **{field: 'alternate'})
                self.adapter.create(text='Other', **{field: 'knownXvalue'})

                results = list(self.adapter.filter(**{
                    field + '_contains': 'known_value alternate'
                }))

                self.assertCountEqual(
                    [item.text for item in results], ['First', 'Second']
                )


class SQLOrderingTests(SQLStorageAdapterTestCase):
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


class StorageAdapterCreateTests(SQLStorageAdapterTestCase):
    """
    Tests for the create function of the storage adapter.
    """

    def test_create_text(self):
        self.adapter.create(text='testing')

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].text, 'testing')

    def test_create_search_text(self):
        self.adapter.create(
            text='testing',
            search_text='test'
        )

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].search_text, 'test')

    def test_create_search_in_response_to(self):
        self.adapter.create(
            text='testing',
            search_in_response_to='test'
        )

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].search_in_response_to, 'test')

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
        self.assertEqual(len(results[0].get_tags()), 1)
        self.assertEqual(results[0].get_tags(), ['ab'])

    def test_create_many_text(self):
        self.adapter.create_many([
            Statement(text='A'),
            Statement(text='B')
        ])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].text, 'A')
        self.assertEqual(results[1].text, 'B')

    def test_create_many_search_text(self):
        self.adapter.create_many([
            Statement(text='A', search_text='a'),
            Statement(text='B', search_text='b')
        ])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].search_text, 'a')
        self.assertEqual(results[1].search_text, 'b')

    def test_create_many_search_in_response_to(self):
        # `search_text` must be present or `search_in_response_to` will be generated based on the `in_response_to` field
        self.adapter.create_many([
            Statement(text='A', search_text='1', search_in_response_to='a'),
            Statement(text='B', search_text='2', search_in_response_to='b')
        ])

        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].search_in_response_to, 'a')
        self.assertEqual(results[1].search_in_response_to, 'b')

    def test_create_many_tags(self):
        self.adapter.create_many([
            Statement(text='A', tags=['first', 'letter']),
            Statement(text='B', tags=['second', 'letter'])
        ])
        results = list(self.adapter.filter())

        self.assertEqual(len(results), 2)
        self.assertIn('letter', results[0].get_tags())
        self.assertIn('letter', results[1].get_tags())
        self.assertIn('first', results[0].get_tags())
        self.assertIn('second', results[1].get_tags())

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


class StorageAdapterUpdateTests(SQLStorageAdapterTestCase):
    """
    Tests for the update function of the storage adapter.
    """

    def assert_search_fields_saved(self, statement):
        stored, = self.adapter.filter(text=statement.text)
        self.assertEqual(stored.search_text, statement.search_text)
        self.assertEqual(stored.search_in_response_to, statement.search_in_response_to)
        self.assertEqual(
            [result.id for result in self.adapter.filter(search_text_contains=statement.search_text)],
            [stored.id],
        )
        self.assertEqual(
            [result.id for result in self.adapter.filter(
                search_in_response_to_contains=statement.search_in_response_to,
            )],
            [stored.id],
        )

    def test_update_creates_searchable_statement(self):
        statement = Statement(
            'Answer', search_text='answer-index',
            in_response_to='Question', search_in_response_to='question-index',
        )

        self.adapter.update(statement)

        self.assert_search_fields_saved(statement)

    def test_update_replaces_indexes_for_an_existing_statement_id(self):
        statement = self.adapter.create(
            text='Answer', search_text='old-answer',
            in_response_to='Old question', search_in_response_to='old-question',
        )
        statement.search_text = 'new-answer'
        statement.in_response_to = 'New question'
        statement.search_in_response_to = 'new-question'

        self.adapter.update(statement)

        self.assert_search_fields_saved(statement)
        self.assertEqual(list(self.adapter.filter(search_text_contains='old-answer')), [])
        self.assertEqual(list(self.adapter.filter(search_in_response_to_contains='old-question')), [])

    def test_update_replaces_indexes_when_matching_text_and_conversation(self):
        self.adapter.create(text='Answer', search_text='old-answer', conversation='training')
        statement = Statement(
            'Answer', search_text='new-answer', conversation='training',
            in_response_to='Question', search_in_response_to='question-index',
        )

        self.adapter.update(statement)

        self.assertEqual(self.adapter.count(), 1)
        self.assert_search_fields_saved(statement)

    def test_optional_missing_indexes_are_saved_as_empty_strings(self):
        statement = self.adapter.create(
            text='Answer', search_text='old-answer', search_in_response_to='old-question',
        )
        statement.search_text = None
        statement.search_in_response_to = None

        self.adapter.update(statement)

        stored, = self.adapter.filter(id=statement.id)
        self.assertEqual(stored.search_text, '')
        self.assertEqual(stored.search_in_response_to, '')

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


class SQLiteDriverURITests(TestCase):

    def test_file_database_uses_sqlite_pragmas(self):
        with TemporaryDirectory() as directory:
            database = Path(directory) / 'statements.sqlite3'
            adapter = SQLStorageAdapter(database_uri='sqlite+pysqlite:///' + str(database))
            try:
                with adapter.engine.connect() as connection:
                    self.assertEqual(
                        connection.exec_driver_sql('PRAGMA journal_mode').scalar(),
                        'wal',
                    )
                    self.assertEqual(
                        connection.exec_driver_sql('PRAGMA synchronous').scalar(),
                        1,
                    )
            finally:
                adapter.close()

    def test_memory_database_accepts_default_and_explicit_drivers(self):
        for uri in ('sqlite+pysqlite://', 'sqlite+pysqlite:///:memory:', 'sqlite://'):
            with self.subTest(database_uri=uri):
                adapter = SQLStorageAdapter(database_uri=uri)
                try:
                    adapter.create(text='SQLite statement', search_text='sqlite statement')

                    self.assertEqual(adapter.count(), 1)
                    self.assertEqual(adapter.get_random().text, 'SQLite statement')
                finally:
                    adapter.close()


class SQLCreateErrorsTests(TestCase):

    def test_failed_insert_does_not_poison_the_scoped_session(self):
        adapter = SQLStorageAdapter(
            database_uri=None, raise_on_missing_search_text=False
        )
        self.addCleanup(adapter.close)
        original = adapter.create(id=1, text='Original', tags=['keep'])

        with self.assertRaises(IntegrityError):
            adapter.create(id=1, text='Duplicate ID', tags=['rolled back'])

        created = adapter.create(id=2, text='Next valid insert', tags=['new'])

        self.assertEqual(adapter.count(), 2)
        stored_original, = adapter.filter(id=original.id)
        stored_created, = adapter.filter(id=created.id)
        self.assertEqual(stored_original.text, 'Original')
        self.assertEqual(stored_original.get_tags(), ['keep'])
        self.assertEqual(stored_created.text, 'Next valid insert')
        self.assertEqual(stored_created.get_tags(), ['new'])
        with adapter.Session() as session:
            self.assertEqual(
                session.query(Tag).filter_by(name='rolled back').count(), 0
            )
