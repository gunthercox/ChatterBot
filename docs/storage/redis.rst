Redis Vector Storage Adapter
============================

.. note::

   **(December, 2025)**:
   The ``RedisVectorStorageAdapter`` is new and experimental functionality introduced as a "beta" feature. Its functionality mightnot yet be fully stable and is subject to change in future releases.

.. meta::
   :description: Redis vector storage for ChatterBot: semantic similarity search, vector embeddings, AI-powered contextual responses with HuggingFace transformers
   :keywords: redis vector database, semantic search, vector embeddings, sentence transformers, AI chatbot, natural language understanding, context-aware responses, vector similarity

.. image:: /_static/Redis_Logo_Red_RGB.svg
   :alt: Redis Logo
   :align: center
   :width: 200
..
    Imaged used in accordance with the Redis Trademark Policy
    https://redis.io/legal/trademark-policy/

The ``RedisVectorStorageAdapter`` enables semantic similarity search for ChatterBot using Redis® as a :term:`vector database`.
Unlike SQL text search, it embeds each statement's ``in_response_to`` text and searches those vectors using cosine distance.

**Key Features:**

- **Semantic Understanding**: Matches responses based on meaning, not just keywords
- **Vector Embeddings**: Uses HuggingFace ``sentence-transformers/all-mpnet-base-v2`` by default
- **Confidence Scoring**: Adds a distance-derived value from 0.0 to 1.0; this is a heuristic, not a calibrated probability
- **Performance Optimized**: Automatic NoOpTagger eliminates unnecessary spaCy processing overhead
- **Context-Aware Responses**: Can retrieve responses for semantically similar inputs with different wording; results depend on the model and stored data

Vectors are mathematical representations of text (multi-dimensional embeddings) that capture semantic relationships.
The adapter compares an input vector with vectors for stored ``in_response_to`` text using **cosine distance**.

For example, consider the following words:

.. code-block:: text

            (Speaking)
                ●
               / \
              /   \
    (Poetry) ●-----● (Rhyming)
              \   /
               \ /
                ●
            (Writing)

The acts of "speaking" and "writing" are both forms of communication, so they
are included in the same cluster, but they are somewhat opposite to each other.
Both "poetry" and "rhyming" closely related, and in some cases might possibly
be used as synonyms within the context of either types of speech or types of
writing.

Redis Setup
-----------

Before you use the ``RedisVectorStorageAdapter`` you will need to install
the dependencies required for `Redis`_ and generating vectors.
This can be done using the ``chatterbot[redis]`` extra when
installing ChatterBot. For example:

.. code-block:: bash

   pip install chatterbot[redis]

You will also need a Redis server with the RediSearch module and vector search
support enabled. An easy way to run one locally is to use Docker:

.. code-block:: yaml
   :caption: docker-compose.yml

   services:
     redis:
       # Use the latest version of the redis-stack image
       image: redis/redis-stack-server:latest
       # Expose the default Redis port
       ports:
         - "6379:6379"
       # Persist the Redis data
       volumes:
         - ./.database/redis/:/data

To start the Redis container, run:

.. code-block:: bash

   docker compose up -d

Likewise, you can run ``docker compose ps`` to review the status of your container, and ``docker compose down`` to stop it. For more information on Docker and ``docker compose``, see the `Docker Compose documentation`_.

Redis Configuration
-------------------

To use the ``RedisVectorStorageAdapter`` you will need to provide the following argument when configuring your ChatterBot instance:

.. code-block:: python

   from chatterbot import ChatBot

   chatbot = ChatBot(
         'Redis Bot',
         storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
         # Optional: Override the default Redis URI
         # database_uri='redis://localhost:6379/0'
   )

The default Redis index name is ``chatterbot``. Set ``index_name`` to use a
separate index, for example when running tests or maintaining independent
chatbots. Chatbots using the same index must use the same embedding model, even
when the models produce vectors of the same dimensions.

.. code-block:: python

   chatbot = ChatBot(
       'Redis Bot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       index_name='my_chatbot',
   )


Storage-Aware Architecture
^^^^^^^^^^^^^^^^^^^^^^^^^^

The Redis adapter selects settings for vector-based search:

- **Automatic Tagger Selection**: Uses ``NoOpTagger`` instead of ``PosLemmaTagger`` to eliminate spaCy model loading overhead
- **Semantic Vector Search**: Automatically selects ``SemanticVectorSearch`` algorithm instead of text-based comparison
- **No Manual Configuration**: These optimizations are applied automatically when using the Redis adapter

This "storage-aware" design adapts ChatterBot's processing pipeline to the
storage adapter. Search quality and performance depend on the model, data,
and Redis deployment.

.. code-block:: python

   # No need to specify tagger or search algorithm - Redis adapter handles it!
   chatbot = ChatBot(
       'Semantic Bot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter'
   )
   # Automatically uses:
   # - NoOpTagger (no spaCy overhead)
   # - SemanticVectorSearch (vector similarity)
   # - Confidence scores derived from cosine distance

Semantic Search vs. Traditional Text Search
-------------------------------------------

The Redis adapter uses **semantic vector search** instead of traditional pattern matching:

.. list-table:: Comparison: Semantic Vector Search vs. Text-Based Search
   :widths: 30 35 35
   :header-rows: 1

   * - Feature
     - Traditional Text Search (SQL)
     - Semantic Vector Search (Redis)
   * - Search Method
     - POS-lemma bigram matching
     - 768-dimensional vector similarity
   * - Context Understanding
     - Text and POS-lemma comparison
     - Vector similarity between embedded contexts
   * - "How are you?" matches "How's it going?"
     - Not guaranteed; depends on the text and comparison configuration
     - May retrieve related responses; depends on the model and stored data
   * - Confidence Scoring
     - Levenshtein distance
     - Distance-derived heuristic: ``max(0, 1 - distance / 2)``
   * - Processing Overhead
     - Requires spaCy models
     - No spaCy needed (NoOpTagger)
   * - Best For
     - Exact pattern matching
     - Conversational AI, context understanding

**Example: Semantic Similarity in Action**

.. code-block:: python

   # These inputs may retrieve related responses, depending on the model and
   # the statements stored in the database:
   response1 = chatbot.get_response("What's the weather like?")
   response2 = chatbot.get_response("How's the climate today?")

   # Redis converts cosine distance to confidence with max(0, 1 - distance / 2):
   # - Vector distance 0.1 -> confidence 0.95 (very similar)
   # - Vector distance 0.5 -> confidence 0.75 (somewhat similar)
   # - Vector distance 1.0 -> confidence 0.50 (loosely related)
   # These labels are illustrative; confidence ranks candidates, not a
   # probability of correctness. Results depend on the embedding model and data.

Class Attributes
----------------

.. autoclass:: chatterbot.storage.RedisVectorStorageAdapter
   :members:

Performance Considerations
--------------------------

**Vector Embedding Model**: By default, the Redis adapter uses ``sentence-transformers/all-mpnet-base-v2`` from HuggingFace:

- **Dimensions**: 768-dimensional embeddings
- The model is downloaded on first use and cached locally. Download size, startup time, and inference speed depend on the model revision and hardware.
- Redis stores FLOAT32 vectors by default. The raw vector data for a 768-dimensional embedding is about 3 KB per statement; Redis index structures and metadata add to actual memory use.

**First-Time Setup**: The embedding model downloads automatically on first use:

.. code-block:: python

  # First initialization downloads the model if it is not cached locally
   chatbot = ChatBot('Bot', storage_adapter='chatterbot.storage.RedisVectorStorageAdapter')
   # Subsequent uses load from cache (fast startup)

**Index Compatibility**: Use the same embedding model for all documents in an index and for queries. When changing models, re-embed the existing statements and rebuild the index, even if the new model has the same number of dimensions. Models with different output dimensions need an index with a matching vector schema.

**Query Limits**: Vector searches consider at most 10,000 candidates. Exact text,
input-context, and persona filters are checked after retrieving candidates, so
selective filters can require additional searches on large indexes.

Embedding Model Configuration
-----------------------------

.. versionadded:: 1.2.8
   Support for configurable embedding models and providers.

The Redis adapter now supports custom embedding models and providers, allowing you to optimize for different use cases:

Default Configuration
^^^^^^^^^^^^^^^^^^^^^

By default, the adapter uses HuggingFace's ``sentence-transformers/all-mpnet-base-v2``:

.. code-block:: python

   chatbot = ChatBot(
       'Bot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter'
   )
   # Uses: sentence-transformers/all-mpnet-base-v2 (768-dim, balanced)

Alternative HuggingFace Models
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Choose different models based on your requirements:

**Smaller Model** (for applications where lower-dimensional embeddings are useful):

.. code-block:: python

   chatbot = ChatBot(
       'FastBot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_model='all-MiniLM-L6-v2'
   )
   # Model: all-MiniLM-L6-v2
   # Dimensions: 384 (vs 768 default)
  # Model size and speed depend on the model revision and hardware.

**Q&A Optimized Model** (for question-answering chatbots):

.. code-block:: python

   chatbot = ChatBot(
       'QABot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_model='multi-qa-mpnet-base-dot-v1'
   )
   # Model: multi-qa-mpnet-base-dot-v1
   # Trained specifically on Q&A datasets
  # Designed for question-answering tasks; evaluate it with your data

**Multilingual Model** (for multi-language support):

.. code-block:: python

   chatbot = ChatBot(
       'MultilingualBot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_model='paraphrase-multilingual-mpnet-base-v2'
   )
   # Model: paraphrase-multilingual-mpnet-base-v2
   # Supports 50+ languages
   # Same 768 dimensions as default

Advanced Embedding Configuration
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Pass additional parameters to the embedding model:

.. code-block:: python

   chatbot = ChatBot(
       'CustomBot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_model='all-MiniLM-L6-v2',
       embedding_kwargs={
           'model_kwargs': {
               'device': 'cpu',  # or 'cuda' for GPU
               'torch_dtype': 'float16'  # Reduce memory usage
           },
           'encode_kwargs': {
               'normalize_embeddings': True,  # L2 normalization
               'batch_size': 32  # Process 32 texts at once
           }
       }
   )

Alternative Embedding Providers
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

**OpenAI Embeddings** (cloud-based, requires API key):

.. code-block:: python

   # Requires: pip install langchain-openai
   # Set: export OPENAI_API_KEY="your-api-key"

   chatbot = ChatBot(
       'OpenAIBot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_provider='openai',
       embedding_model='text-embedding-3-small',
       embedding_kwargs={'dimensions': 1536}
   )
   # Pros: High quality, fast API calls
   # Cons: Costs money per token, requires internet

**Cohere Embeddings** (cloud-based, requires API key):

.. code-block:: python

   # Requires: pip install langchain-cohere
   # Set: export COHERE_API_KEY="your-api-key"

   chatbot = ChatBot(
       'CohereBot',
       storage_adapter='chatterbot.storage.RedisVectorStorageAdapter',
       embedding_provider='cohere',
       embedding_model='embed-english-v3.0'
   )
   # Pros: Optimized for semantic search
   # Cons: Subscription-based, requires internet

Model Selection Guide
^^^^^^^^^^^^^^^^^^^^^

.. list-table:: Embedding Model Comparison
   :widths: 25 20 20 35
   :header-rows: 1

   * - Use Case
     - Recommended Model
     - Dimensions
     - Trade-offs
   * - General chatbot (default)
     - ``sentence-transformers/all-mpnet-base-v2``
     - 768
     - General-purpose 768-dimensional embeddings
   * - High-throughput / limited resources
     - ``all-MiniLM-L6-v2``
     - 384
     - Lower-dimensional embeddings; benchmark quality and speed for your workload
   * - Question-answering bot
     - ``multi-qa-mpnet-base-dot-v1``
     - 768
     - Q&A-oriented model; evaluate quality on your data
   * - Multilingual bot
     - ``paraphrase-multilingual-mpnet-base-v2``
     - 768
     - Supports 50+ languages, same size
   * - Cloud/Production (API)
     - OpenAI or Cohere
     - Model-dependent
     - Managed API; requires credentials and may incur usage costs

The examples above show the supported provider and model configuration options. OpenAI and Cohere providers require their respective LangChain integration packages, which are not installed by the ``redis`` extra:

.. code-block:: bash

  pip install langchain-openai
  # or
  pip install langchain-cohere

More on Vector Databases & Semantic Search
-------------------------------------------

For those looking to learn more about vector databases, vector embeddings, and semantic search in AI applications:

.. list-table:: Vector Database & AI Learning Resources
   :widths: 50 50
   :header-rows: 1

   * - Topic
     - Resource Link
   * - What is a vector database?
     - https://www.mongodb.com/resources/basics/databases/vector-databases
   * - Why use a vector database?
     - https://stackoverflow.blog/2023/09/20/do-you-need-a-specialized-vector-database-to-implement-vector-search-well/
   * - How to choose a vector database?
     - https://learn.microsoft.com/en-us/azure/cosmos-db/mongodb/vcore/vector-search-ai
   * - Redis as a vector database
     - https://redis.io/docs/latest/develop/interact/search-and-query/advanced-concepts/vectors/
   * - Sentence Transformers (Embeddings)
     - https://www.sbert.net/
   * - Understanding Cosine Similarity
     - https://en.wikipedia.org/wiki/Cosine_similarity
   * - Vector Search for AI/LLMs
     - https://www.pinecone.io/learn/vector-search-basics/


:sub:`* Redis is a registered trademark of Redis Ltd. Any rights therein are reserved to Redis Ltd.`


.. _Redis: https://redis.io/docs/latest/operate/oss_and_stack/install/install-redis/
.. _Docker Compose documentation: https://docs.docker.com/compose/
