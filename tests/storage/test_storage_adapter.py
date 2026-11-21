from unittest import TestCase
from chatterbot.storage import StorageAdapter


class StorageAdapterTestCase(TestCase):
    """
    This test case is for the StorageAdapter base class.
    Although this class is not intended for direct use,
    this test case ensures that exceptions requiring
    basic functionality are triggered when needed.
    """

    @classmethod
    def setUpClass(cls):
        cls.adapter = StorageAdapter()

    def test_count(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.count()

    def test_filter(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.filter()

    def test_remove(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.remove('')

    def test_create(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.create()

    def test_create_many(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.create_many([])

    def test_update(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.update('')

    def test_get_random(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.get_random()

    def test_sample_filtered_statements(self):
        from unittest.mock import patch

        with patch('chatterbot.storage.storage_adapter.random.randrange', side_effect=[0, 0, 1]):
            result = self.adapter._get_random_from_statements(iter(['first', 'second', 'third']))

        self.assertEqual(result, 'second')

    def test_sample_no_matching_statements(self):
        with self.assertRaises(StorageAdapter.NoMatchingStatementsException):
            self.adapter._get_random_from_statements(iter([]))

    def test_drop(self):
        with self.assertRaises(StorageAdapter.AdapterMethodNotImplementedError):
            self.adapter.drop()

    def test_get_model_invalid(self):
        with self.assertRaises(AttributeError):
            self.adapter.get_model('invalid')

    def test_get_object_invalid(self):
        with self.assertRaises(AttributeError):
            self.adapter.get_object('invalid')
