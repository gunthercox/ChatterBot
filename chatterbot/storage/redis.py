from datetime import datetime, timezone
import json
import random
from typing import cast
from chatterbot.storage import StorageAdapter
from chatterbot.conversation import Statement as StatementObject


_REDIS_GLOB_METACHARACTERS = frozenset(r'\*?[')


def _redis_index_key_scan_pattern(index_name):
    escaped_index_name = ''.join(
        '\\' + character if character in _REDIS_GLOB_METACHARACTERS else character
        for character in index_name
    )
    return f'{escaped_index_name}:*'


class RedisVectorStorageAdapter(StorageAdapter):
    """
    .. warning:: BETA feature (Released March, 2025): this storage adapter is new
        and experimental. Its functionality and default parameters might change
        in the future and its behavior has not yet been finalized.

    The RedisVectorStorageAdapter allows ChatterBot to store conversation
    data in a redis instance using vector embeddings for semantic similarity search.

    All parameters are optional, by default a redis instance on localhost is assumed.

    :keyword database_uri: eg: redis://localhost:6379/0',
        The database_uri can be specified to choose a redis instance.
    :type database_uri: str

    :keyword index_name: Redis search index and key prefix. Defaults to 'chatterbot'.
    :type index_name: str

    :keyword embedding_model: The name of the embedding model to use.
        Default: 'sentence-transformers/all-mpnet-base-v2' (768-dim, balanced speed/quality).
        Alternatives: 'all-MiniLM-L6-v2' (384-dim, faster), 'multi-qa-mpnet-base-dot-v1' (768-dim, Q&A optimized),
        'paraphrase-multilingual-mpnet-base-v2' (768-dim, multilingual).
    :type embedding_model: str

    :keyword embedding_provider: The embedding provider to use. Options: 'huggingface' (default),
        'openai', 'cohere'. Requires corresponding packages (langchain-openai, langchain-cohere).
    :type embedding_provider: str

    :keyword embedding_kwargs: Additional keyword arguments to pass to the embedding provider.
        For HuggingFace: model_kwargs (device, torch_dtype), encode_kwargs (normalize_embeddings, batch_size).
        For OpenAI: model name (e.g., 'text-embedding-3-small'), dimensions.
        For Cohere: model name (e.g., 'embed-english-v3.0').
    :type embedding_kwargs: dict

    Architecture:
    -------------
    Unlike SQL storage adapters that use indexed text fields (search_text,
    search_in_response_to) for string-based similarity matching, Redis uses
    vector embeddings for semantic similarity. The 'in_response_to' field is
    embedded as a vector, enabling the system to find statements that respond
    to semantically similar inputs.

    When used with SemanticVectorSearch, this adapter returns the best matching
    response directly from Phase 1 search. The semantic vector similarity already
    captures contextual closeness, making the traditional Phase 2 variation search
    (used in indexed text search) redundant.

    For SQL with indexed text search:

    - Phase 1 finds a match based on string similarity (Levenshtein distance)
    - Phase 2 finds variations of that match to get diverse responses
    - This makes sense because you might have multiple instances of similar statements
      learned from different conversations that provide different response options

    For Redis with semantic vectors:

    - Phase 1 finds semantically similar responses using vector embeddings
    - The semantic similarity already captures the "closeness" we want
    - Phase 2 would be redundant - we already have the best semantic match
    - The vector search inherently considers the entire semantic space, not just
      exact string matches, so additional variation searching is unnecessary

    NOTES:

    * Unlike other database based storage adapters, the RedisVectorStorageAdapter
      does not leverage `search_text` and `search_in_response_to` fields for indexing.
      Instead, it uses vector embeddings to find similar statements based on
      semantic similarity. This allows for more flexible and context-aware matching.
    """

    class RedisMetaDataType:
        """
        Subclass for redis config metadata type enumerator.
        """
        TAG = 'tag'
        TEXT = 'text'
        NUMERIC = 'numeric'

    def __init__(self, **kwargs):
        super().__init__(**kwargs)

        index_name = kwargs.get('index_name', 'chatterbot')
        if not isinstance(index_name, str) or not index_name:
            raise ValueError('Redis index_name must be a non-empty string.')

        from chatterbot.vectorstores import RedisVectorStore
        from langchain_redis import RedisConfig

        self.database_uri = kwargs.get('database_uri', 'redis://localhost:6379/0')

        # https://reference.langchain.com/python/integrations/langchain_redis/
        config = RedisConfig(
            index_name=index_name,
            redis_url=self.database_uri,
            content_field='in_response_to',
            legacy_key_format=False,
            metadata_schema=[
                {
                    'name': 'conversation',
                    'type': self.RedisMetaDataType.TAG,
                },
                {
                    'name': 'text',
                    'type': self.RedisMetaDataType.TEXT,
                },
                {
                    'name': 'created_at',
                    'type': self.RedisMetaDataType.NUMERIC,
                },
                {
                    'name': 'persona',
                    'type': self.RedisMetaDataType.TEXT,
                },
                {
                    'name': 'tags',
                    'type': self.RedisMetaDataType.TAG,
                    # 'separator': '|'
                },
            ],
        )

        # Configure embedding model
        embedding_provider = kwargs.get('embedding_provider', 'huggingface').lower()
        embedding_model = kwargs.get(
            'embedding_model',
            'sentence-transformers/all-mpnet-base-v2'
        )
        embedding_kwargs = kwargs.get('embedding_kwargs', {})

        self.logger.info(f'Loading {embedding_provider} embeddings: {embedding_model}')

        # Initialize embeddings based on provider
        if embedding_provider == 'huggingface':
            from langchain_huggingface import HuggingFaceEmbeddings
            embeddings = HuggingFaceEmbeddings(
                model_name=embedding_model,
                **embedding_kwargs
            )
        elif embedding_provider == 'openai':
            try:
                from langchain_openai import OpenAIEmbeddings
                embeddings = OpenAIEmbeddings(
                    model=embedding_model,
                    **embedding_kwargs
                )
            except ImportError:
                raise ImportError(
                    "OpenAI embeddings require 'langchain-openai' package. "
                    "Install with: pip install langchain-openai"
                )
        elif embedding_provider == 'cohere':
            try:
                from langchain_cohere import CohereEmbeddings
                embeddings = CohereEmbeddings(
                    model=embedding_model,
                    **embedding_kwargs
                )
            except ImportError:
                raise ImportError(
                    "Cohere embeddings require 'langchain-cohere' package. "
                    "Install with: pip install langchain-cohere"
                )
        else:
            raise ValueError(
                f"Unsupported embedding provider: {embedding_provider}. "
                "Supported providers: 'huggingface', 'openai', 'cohere'"
            )

        self.logger.info('Creating Redis Vector Store')

        self.vector_store = RedisVectorStore(embeddings, config=config)

    def get_preferred_tagger(self):
        """
        Redis uses vector embeddings and doesn't need POS-lemma indexing.
        Returns NoOpTagger to avoid unnecessary spaCy processing.
        """
        from chatterbot.tagging import NoOpTagger
        return NoOpTagger

    def get_preferred_search_algorithm(self):
        """
        Redis uses semantic vector search instead of text-based matching.
        Returns the name of the SemanticVectorSearch algorithm.
        """
        return 'semantic_vector_search'

    def get_statement_model(self):
        """
        Return the statement model.
        """
        from langchain_core.documents import Document

        # Add the extra_statement_field_names attribute expected by StorageAdapter
        if not hasattr(Document, 'extra_statement_field_names'):
            Document.extra_statement_field_names = []

        return Document

    def _calculate_confidence_from_distance(self, distance):
        """
        Convert Redis cosine distance to confidence score.

        :param distance: Cosine distance from Redis (0 = identical, 2 = opposite)
        :return: Confidence score (1.0 = identical, 0.0 = opposite)
        """
        if distance is not None:
            return max(0.0, 1.0 - (float(distance) / 2.0))
        return 0.0

    def _add_confidence_to_results(self, results):
        """
        Add confidence scores to similarity search results.

        :param results: List of (document, distance) tuples from similarity_search_with_score
        :return: List of documents with confidence in metadata
        """
        documents = []
        for doc, distance in results:
            doc.metadata['confidence'] = self._calculate_confidence_from_distance(distance)
            documents.append(doc)
        return documents

    def model_to_object(self, document):

        in_response_to = document.page_content

        # If the value is an empty string, set it to None
        # to match the expected type (the vector store does
        # not use null values)
        if in_response_to == '':
            in_response_to = None

        values = {
            'in_response_to': in_response_to,
        }

        if document.id:
            values['id'] = document.id

        values.update(document.metadata)
        values.setdefault('search_text', values.get('text', ''))
        values.setdefault('search_in_response_to', in_response_to or '')

        # Convert Unix timestamp back to datetime for StatementObject
        # Redis may return this as int, float, or string representation
        if 'created_at' in values:
            created_at_value = values['created_at']
            if isinstance(created_at_value, str):
                # Convert string to float first
                created_at_value = float(created_at_value)
            if isinstance(created_at_value, (int, float)):
                values['created_at'] = datetime.fromtimestamp(created_at_value, timezone.utc)

        tags = values['tags']
        values['tags'] = list(set(tags.split('|') if tags else []))

        return StatementObject(**values)

    def _strip_key_prefix(self, key):
        prefix = self.vector_store.config.key_prefix
        marker = f'{prefix}:'
        if prefix and key.startswith(marker):
            return key[len(marker):]
        return key

    def count(self) -> int:
        """
        Return the number of statement entries in the database.
        """
        index_name = self.vector_store.config.index_name
        client = self.vector_store.index.client

        # Count only keys matching the ChatterBot index prefix
        count = 0
        for _ in client.scan_iter(_redis_index_key_scan_pattern(index_name)):
            count += 1
        return count

    def remove(self, statement):
        """
        Removes the statement that matches the input text.
        Removes any responses from statements where the response text matches
        the input text.
        """
        if isinstance(statement, str):
            matches = self.filter(text=statement, page_size=1)
            if not matches:
                return
            statement = matches[0]
        if statement.id:
            key = self._strip_key_prefix(statement.id)
            self.vector_store.delete(ids=[key])

    def filter(self, page_size=None, **kwargs):
        """
        Returns a list of objects from the database.
        The kwargs parameter can contain any number
        of attributes. Only objects which contain all
        listed attributes and in which all values match
        for all listed attributes will be returned.

        kwargs:
            - conversation
            - persona
            - tags
            - in_response_to
            - text
            - exclude_text
            - exclude_text_words
            - persona_not_startswith
            - search_text_contains
            - search_in_response_to_contains
            - order_by
        """
        from redisvl.query.filter import Tag

        stream = kwargs.pop('_stream', False)
        if page_size is not None and page_size <= 0:
            return []
        batch_size = min(page_size or 1000, 10000)

        # https://redis.io/docs/latest/develop/interact/search-and-query/advanced-concepts/query_syntax/
        filter_condition = None

        ordering = kwargs.get('order_by', None)

        if ordering:
            ordering = ','.join(ordering)

        if 'conversation' in kwargs:
            query = Tag('conversation') == kwargs['conversation']
            if filter_condition:
                filter_condition &= query
            else:
                filter_condition = query

        if 'tags' in kwargs:
            query = Tag('tags') == kwargs['tags']
            if filter_condition:
                filter_condition &= query
            else:
                filter_condition = query

        def matches(statement):
            for field in ('text', 'in_response_to', 'persona'):
                if field in kwargs and getattr(statement, field) != kwargs[field]:
                    return False
            if 'search_text' in kwargs and statement.text != kwargs['search_text']:
                return False
            if 'search_in_response_to' in kwargs and statement.in_response_to != kwargs['search_in_response_to']:
                return False
            if statement.text in (kwargs.get('exclude_text') or []):
                return False
            if any(word.lower() in statement.text.lower() for word in (kwargs.get('exclude_text_words') or [])):
                return False
            prefix = kwargs.get('persona_not_startswith')
            return not prefix or not (statement.persona or '').startswith(prefix)

        def vector_search(query):
            limit = batch_size
            while True:
                results = self.vector_store.similarity_search_with_score(
                    query,
                    k=limit,
                    return_all=True,
                    filter=filter_condition,
                    sort_by=ordering,
                )
                documents = self._add_confidence_to_results(results)
                statements = [
                    statement for document in documents
                    if matches(statement := self.model_to_object(document))
                ]
                if len(statements) >= (page_size or batch_size) or len(results) < limit or limit >= 10000:
                    return statements[:page_size]
                limit = min(limit * 2, 10000)

        if 'search_text_contains' in kwargs:
            # Find statements whose text (responses) are similar.
            #
            # Use semantic similarity on the search query itself. This finds responses
            # that would be semantically appropriate, even if they don't share exact words.
            #
            # Our vectors are of 'in_response_to' (what was said TO the bot),
            # not 'text' (what the bot said). So we use the query as if it were an input,
            # and find statements that would respond to similar inputs. The result is
            # statements whose context (in_response_to) is similar, which tends to yield
            # similar responses.
            _search_query = kwargs['search_text_contains']

            return vector_search(_search_query)

        ordering = kwargs.get('order_by', None)

        if ordering:
            # Redis can't sort by 'id' (it's the key, not a field)
            # Use 'created_at' instead which provides chronological ordering
            ordering = ['created_at' if field == 'id' else field for field in ordering]
            ordering = ','.join(ordering)

        if 'search_in_response_to_contains' in kwargs:
            _search_text = kwargs.get('search_in_response_to_contains', '')

            return vector_search(_search_text)
        else:
            result_limit = None if stream else page_size

            def iter_statements():
                count = 0
                offset = 0
                while result_limit is None or count < result_limit:
                    documents = self.vector_store.query_search(
                        k=batch_size,
                        filter=filter_condition,
                        sort_by=ordering,
                        offset=offset,
                    )
                    for document in documents:
                        statement = self.model_to_object(document)
                        if matches(statement):
                            yield statement
                            count += 1
                            if result_limit is not None and count >= result_limit:
                                return
                    if len(documents) < batch_size:
                        break
                    offset += len(documents)

            statements = iter_statements()
            return statements if stream else list(statements)

    def create(
        self,
        text,
        in_response_to=None,
        tags=None,
        **kwargs
    ):
        """
        Creates a new statement matching the keyword arguments specified.
        Returns the created statement.
        """
        # from langchain_community.vectorstores.redis.constants import REDIS_TAG_SEPARATOR

        _default_date = datetime.now()

        # Prevent duplicate tag entries in the database
        unique_tags = list(set(tags)) if tags else []

        # Handle created_at: convert datetime to timestamp if needed
        created_at_value = kwargs.get('created_at')
        if isinstance(created_at_value, datetime):
            if created_at_value.tzinfo is None:
                created_at_value = created_at_value.replace(tzinfo=timezone.utc)
            created_at_timestamp = created_at_value.timestamp()
        elif created_at_value is not None:
            created_at_timestamp = created_at_value
        else:
            created_at_timestamp = _default_date.timestamp()

        metadata = {
            'text': text,
            'category': kwargs.get('category', ''),
            # Store created_at as Unix timestamp with microseconds (float)
            # This provides full datetime precision while maintaining Redis NUMERIC field compatibility
            'created_at': created_at_timestamp,
            'tags': '|'.join(unique_tags) if unique_tags else '',
            'conversation': kwargs.get('conversation', ''),
            'persona': kwargs.get('persona', ''),
        }

        ids = self.vector_store.add_texts([in_response_to or ''], [metadata])

        metadata['created_at'] = datetime.fromtimestamp(created_at_timestamp, timezone.utc)
        metadata['tags'] = unique_tags
        metadata.pop('text')
        statement = StatementObject(
            id=ids[0],
            text=text,
            in_response_to=in_response_to,
            **metadata
        )
        return statement

    def create_many(self, statements):
        """
        Creates multiple statement entries.
        """
        Document = self.get_statement_model()
        documents = [
            Document(
                page_content=statement.in_response_to or '',
                metadata={
                    'text': statement.text,
                    'conversation': statement.conversation or '',
                    'created_at': statement.created_at.timestamp(),
                    'persona': statement.persona or '',
                    # Prevent duplicate tag entries in the database
                    'tags': '|'.join(
                        list(set(statement.tags))
                    ) if statement.tags else '',
                }
            ) for statement in statements
        ]

        self.logger.info('Adding documents to the vector store')

        self.vector_store.add_documents(documents)

    def update(self, statement):
        """
        Modifies an entry in the database.
        Creates an entry if one does not exist.
        """
        # Prevent duplicate tag entries in the database
        unique_tags = list(set(statement.tags)) if statement.tags else []

        metadata = {
            'text': statement.text,
            'conversation': statement.conversation or '',
            'created_at': statement.created_at.timestamp(),
            'persona': statement.persona or '',
            'tags': '|'.join(unique_tags) if unique_tags else '',
        }

        Document = self.get_statement_model()
        document = Document(
            page_content=statement.in_response_to or '',
            metadata=metadata,
        )

        if statement.id:
            # When updating with an existing ID, first delete the old entry
            # to ensure a duplicate entry is not created
            key = self._strip_key_prefix(statement.id)

            self.vector_store.delete(ids=[key])

            self.vector_store.add_texts(
                [document.page_content], [metadata], keys=[key]
            )
        else:
            self.vector_store.add_documents([document])

    def get_random(self, **filters):
        """
        Returns a random statement from the database.
        """
        if filters:
            supported = {
                'conversation', 'persona', 'tags', 'in_response_to', 'text',
                'exclude_text', 'exclude_text_words', 'persona_not_startswith',
                'search_text', 'search_in_response_to', 'search_text_contains',
                'search_in_response_to_contains', 'order_by', 'page_size',
            }
            unsupported = filters.keys() - supported
            if unsupported:
                raise ValueError('Unsupported Redis filters: {}'.format(', '.join(sorted(unsupported))))
            return self._get_random_from_statements(self.filter(_stream=True, **filters))

        client = self.vector_store.index.client

        random_key = None
        pattern = _redis_index_key_scan_pattern(self.vector_store.config.index_name)
        for index, key in enumerate(client.scan_iter(pattern), 1):
            if random.randrange(index) == 0:
                random_key = key

        if random_key:
            # Get the hash data from Redis
            data = cast(dict[bytes | str, bytes | str], client.hgetall(random_key))

            if data:
                content_field = self.vector_store.config.content_field
                embedding_field = self.vector_store.config.embedding_field
                fields = {}
                for key, value in data.items():
                    key = key.decode() if isinstance(key, bytes) else key
                    if key == embedding_field:
                        continue
                    value = value.decode() if isinstance(value, bytes) else value
                    fields[key] = value

                metadata_json = fields.pop('_metadata_json', None)
                if metadata_json is not None:
                    metadata = json.loads(metadata_json)
                    in_response_to = fields.get(content_field, '')
                else:
                    in_response_to = fields.pop(content_field, '')
                    metadata = fields

                # Create a Document-like object to use with model_to_object
                Document = self.get_statement_model()
                document = Document(
                    page_content=in_response_to if in_response_to else '',
                    metadata=metadata,
                    id=random_key.decode() if isinstance(random_key, bytes) else random_key
                )

                return self.model_to_object(document)

        raise self.NoMatchingStatementsException()

    def drop(self):
        """
        Remove all existing documents from the database.
        """
        self.vector_store.index.clear()

    def close(self):
        """
        Close the Redis client connection.
        """
        if hasattr(self, 'vector_store') and hasattr(self.vector_store, 'index'):
            if hasattr(self.vector_store.index, 'client'):
                self.vector_store.index.client.close()
