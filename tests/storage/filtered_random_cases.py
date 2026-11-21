class FilteredRandomCases:
    def test_get_random_applies_response_filters(self):
        self.adapter.create(text='C plus plus is safe', conversation='wanted', persona='human:', tags=['wanted'])
        self.adapter.create(text='C++ syntax', conversation='wanted', persona='human:', tags=['wanted'])
        self.adapter.create(text='FORBIDDEN text', conversation='wanted', persona='human:', tags=['wanted'])
        self.adapter.create(text='Excluded exactly', conversation='wanted', persona='human:', tags=['wanted'])
        self.adapter.create(text='Wrong persona', conversation='wanted', persona='avoid:bot', tags=['wanted'])
        self.adapter.create(text='Wrong conversation', conversation='other', persona='human:', tags=['wanted'])
        self.adapter.create(text='Wrong tag', conversation='wanted', persona='human:', tags=['other'])

        result = self.adapter.get_random(
            conversation='wanted', tags=['wanted'], exclude_text=['Excluded exactly'],
            exclude_text_words=['c++', 'forbidden'], persona_not_startswith='avoid:',
        )

        self.assertEqual(result.text, 'C plus plus is safe')

    def test_get_random_no_matching_records(self):
        from chatterbot.storage import StorageAdapter

        self.adapter.create(text='Forbidden response')
        with self.assertRaises(StorageAdapter.NoMatchingStatementsException):
            self.adapter.get_random(exclude_text_words=['forbidden'])

    def test_get_random_treats_percent_as_literal(self):
        self.adapter.create(text='Percent % symbol')
        self.adapter.create(text='Safe response')

        self.assertEqual(self.adapter.get_random(exclude_text_words=['%']).text, 'Safe response')

    def test_get_random_samples_each_matching_statement_once(self):
        from unittest.mock import patch

        self.adapter.create(text='Two tags', tags=['first', 'second'])
        self.adapter.create(text='One tag', tags=['first'])
        with patch('chatterbot.storage.storage_adapter.random.randrange', return_value=0) as random_index:
            self.adapter.get_random(tags=['first', 'second'])

        self.assertEqual(random_index.call_count, 2)