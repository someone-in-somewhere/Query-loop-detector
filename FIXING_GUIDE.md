# Fixing Query-in-Loop Patterns - Best Practices Guide

## Overview

Sau khi tool detect được query-in-loop patterns, document này sẽ hướng dẫn cách fix các patterns này một cách hiệu quả.

## Common Patterns và Solutions

### Pattern 1: Simple Loop Query

#### ❌ Bad Code (Detected by Tool)

```kotlin
// Reported by tool:
// Pattern: ItemDao.getItemById
// Occurrences: 100 times
// Total Duration: 3000 ms

class ItemRepository(private val itemDao: ItemDao) {
    suspend fun loadItemDetails(itemIds: List<Int>): List<ItemDetail> {
        val details = mutableListOf<ItemDetail>()
        
        for (id in itemIds) {
            // Query in loop! 100 queries for 100 items
            val item = itemDao.getItemById(id)
            details.add(ItemDetail(item))
        }
        
        return details
    }
}
```

#### ✅ Good Code (Fixed)

**Solution 1: Batch Query with IN clause**

```kotlin
class ItemRepository(private val itemDao: ItemDao) {
    suspend fun loadItemDetails(itemIds: List<Int>): List<ItemDetail> {
        // Single query for all items!
        val items = itemDao.getItemsByIds(itemIds)
        return items.map { ItemDetail(it) }
    }
}

// DAO
@Dao
interface ItemDao {
    @Query("SELECT * FROM items WHERE id IN (:ids)")
    suspend fun getItemsByIds(ids: List<Int>): List<Item>
}
```

**Performance improvement:** 
- Before: 100 queries × 30ms = 3000ms
- After: 1 query × 50ms = 50ms
- **60× faster!** ⚡

---

### Pattern 2: Nested Loop Queries

#### ❌ Bad Code

```kotlin
// Reported by tool:
// Pattern: OrderDao.getOrdersByUserId
// Occurrences: 500 times (50 users × 10 orders each)
// Total Duration: 15000 ms

class OrderRepository(
    private val userDao: UserDao,
    private val orderDao: OrderDao
) {
    suspend fun loadAllUserOrders(): Map<User, List<Order>> {
        val users = userDao.getAllUsers() // 50 users
        val result = mutableMapOf<User, List<Order>>()
        
        for (user in users) {
            // First loop: query orders for each user
            val orders = orderDao.getOrdersByUserId(user.id)
            
            for (order in orders) {
                // Nested loop: query items for each order
                val items = itemDao.getItemsByOrderId(order.id)
                order.items = items
            }
            
            result[user] = orders
        }
        
        return result
    }
}
```

#### ✅ Good Code (Fixed)

**Solution: Use JOINs and batch loading**

```kotlin
class OrderRepository(
    private val userDao: UserDao,
    private val orderDao: OrderDao,
    private val itemDao: ItemDao
) {
    suspend fun loadAllUserOrders(): Map<User, List<Order>> {
        // Step 1: Get all users (1 query)
        val users = userDao.getAllUsers()
        val userIds = users.map { it.id }
        
        // Step 2: Get all orders for all users (1 query)
        val orders = orderDao.getOrdersByUserIds(userIds)
        
        // Step 3: Get all items for all orders (1 query)
        val orderIds = orders.map { it.id }
        val items = itemDao.getItemsByOrderIds(orderIds)
        
        // Step 4: Group in memory (no queries)
        val itemsByOrderId = items.groupBy { it.orderId }
        val ordersWithItems = orders.map { order ->
            order.copy(items = itemsByOrderId[order.id] ?: emptyList())
        }
        val ordersByUserId = ordersWithItems.groupBy { it.userId }
        
        // Step 5: Map to result
        return users.associateWith { user ->
            ordersByUserId[user.id] ?: emptyList()
        }
    }
}

// Enhanced DAOs
@Dao
interface OrderDao {
    @Query("SELECT * FROM orders WHERE user_id IN (:userIds)")
    suspend fun getOrdersByUserIds(userIds: List<Int>): List<Order>
}

@Dao
interface ItemDao {
    @Query("SELECT * FROM items WHERE order_id IN (:orderIds)")
    suspend fun getItemsByOrderIds(orderIds: List<Int>): List<Item>
}
```

**Performance improvement:**
- Before: 50 user queries + 500 order queries + 5000 item queries = 15000ms
- After: 1 + 1 + 1 queries = 150ms
- **100× faster!** 🚀

---

### Pattern 3: Loop with Relations

#### ❌ Bad Code

```kotlin
// Reported by tool:
// Pattern: ProfileDao.getProfile
// Occurrences: 200 times
// Source: FeedViewModel.kt:89

class FeedViewModel(
    private val postDao: PostDao,
    private val profileDao: ProfileDao
) : ViewModel() {
    fun loadFeed(): List<PostWithProfile> {
        val posts = postDao.getAllPosts() // 200 posts
        
        return posts.map { post ->
            // Query in loop for each post's author
            val profile = profileDao.getProfile(post.authorId)
            PostWithProfile(post, profile)
        }
    }
}
```

#### ✅ Good Code (Fixed)

**Solution: Use Room Relations or batch load**

**Option 1: Room @Relation (recommended)**

```kotlin
@Entity(tableName = "posts")
data class Post(
    @PrimaryKey val id: Int,
    val authorId: Int,
    val content: String
)

@Entity(tableName = "profiles")
data class Profile(
    @PrimaryKey val id: Int,
    val name: String,
    val avatar: String
)

data class PostWithProfile(
    @Embedded val post: Post,
    @Relation(
        parentColumn = "authorId",
        entityColumn = "id"
    )
    val profile: Profile
)

@Dao
interface PostDao {
    // Room automatically handles the join!
    @Transaction
    @Query("SELECT * FROM posts")
    suspend fun getAllPostsWithProfiles(): List<PostWithProfile>
}

class FeedViewModel(private val postDao: PostDao) : ViewModel() {
    fun loadFeed(): List<PostWithProfile> {
        // Single query with JOIN!
        return postDao.getAllPostsWithProfiles()
    }
}
```

**Option 2: Manual batch loading**

```kotlin
class FeedViewModel(
    private val postDao: PostDao,
    private val profileDao: ProfileDao
) : ViewModel() {
    fun loadFeed(): List<PostWithProfile> {
        // Query 1: Get all posts
        val posts = postDao.getAllPosts()
        
        // Query 2: Get all unique profiles
        val authorIds = posts.map { it.authorId }.distinct()
        val profiles = profileDao.getProfilesByIds(authorIds)
        val profileMap = profiles.associateBy { it.id }
        
        // Combine in memory
        return posts.mapNotNull { post ->
            profileMap[post.authorId]?.let { profile ->
                PostWithProfile(post, profile)
            }
        }
    }
}

@Dao
interface ProfileDao {
    @Query("SELECT * FROM profiles WHERE id IN (:ids)")
    suspend fun getProfilesByIds(ids: List<Int>): List<Profile>
}
```

**Performance improvement:**
- Before: 200 queries × 25ms = 5000ms
- After: 1 query (with JOIN) = 80ms
- **62× faster!** 💨

---

### Pattern 4: Loop trong RecyclerView Adapter

#### ❌ Bad Code

```kotlin
// Reported by tool:
// Pattern: CacheDao.getCacheData
// Occurrences: 50 times
// Source: MessageAdapter.kt:45

class MessageAdapter : RecyclerView.Adapter<MessageViewHolder>() {
    private val cacheDao: CacheDao = // ...
    
    override fun onBindViewHolder(holder: MessageViewHolder, position: Int) {
        val message = messages[position]
        
        // Query in loop! Called for every visible item
        val cacheData = cacheDao.getCacheData(message.id)
        holder.bind(message, cacheData)
    }
}
```

#### ✅ Good Code (Fixed)

**Solution: Preload all data before binding**

```kotlin
class MessageAdapter : RecyclerView.Adapter<MessageViewHolder>() {
    private var messages: List<Message> = emptyList()
    private var cacheDataMap: Map<Int, CacheData> = emptyMap()
    
    fun setData(messages: List<Message>, cacheData: Map<Int, CacheData>) {
        this.messages = messages
        this.cacheDataMap = cacheData
        notifyDataSetChanged()
    }
    
    override fun onBindViewHolder(holder: MessageViewHolder, position: Int) {
        val message = messages[position]
        // No query! Just map lookup
        val cacheData = cacheDataMap[message.id]
        holder.bind(message, cacheData)
    }
}

// In ViewModel or Fragment
class MessageViewModel : ViewModel() {
    fun loadMessages(): Pair<List<Message>, Map<Int, CacheData>> {
        val messages = messageDao.getAllMessages()
        val messageIds = messages.map { it.id }
        
        // Single batch query
        val cacheData = cacheDao.getCacheDataByIds(messageIds)
        val cacheMap = cacheData.associateBy { it.messageId }
        
        return messages to cacheMap
    }
}
```

---

### Pattern 5: Loop với Pagination

#### ❌ Bad Code

```kotlin
// Reported by tool:
// Pattern: CommentDao.getCommentsByPostId
// Occurrences: 20 times (per page)
// Happens on every page load

class PostPagingSource(
    private val postDao: PostDao,
    private val commentDao: CommentDao
) : PagingSource<Int, PostWithComments>() {
    
    override suspend fun load(params: LoadParams<Int>): LoadResult<Int, PostWithComments> {
        val posts = postDao.getPostsPage(params.key ?: 0, params.loadSize)
        
        // Query in loop for each post's comments
        val postsWithComments = posts.map { post ->
            val comments = commentDao.getCommentsByPostId(post.id)
            PostWithComments(post, comments)
        }
        
        return LoadResult.Page(/* ... */)
    }
}
```

#### ✅ Good Code (Fixed)

**Solution: Load comments in batch per page**

```kotlin
class PostPagingSource(
    private val postDao: PostDao,
    private val commentDao: CommentDao
) : PagingSource<Int, PostWithComments>() {
    
    override suspend fun load(params: LoadParams<Int>): LoadResult<Int, PostWithComments> {
        // Load posts for current page
        val posts = postDao.getPostsPage(params.key ?: 0, params.loadSize)
        
        // Batch load all comments for current page's posts
        val postIds = posts.map { it.id }
        val comments = commentDao.getCommentsByPostIds(postIds)
        val commentsByPostId = comments.groupBy { it.postId }
        
        // Combine in memory
        val postsWithComments = posts.map { post ->
            PostWithComments(
                post = post,
                comments = commentsByPostId[post.id] ?: emptyList()
            )
        }
        
        return LoadResult.Page(
            data = postsWithComments,
            prevKey = if (params.key == 0) null else params.key?.minus(1),
            nextKey = if (posts.isEmpty()) null else params.key?.plus(1) ?: 1
        )
    }
}

@Dao
interface CommentDao {
    @Query("SELECT * FROM comments WHERE post_id IN (:postIds)")
    suspend fun getCommentsByPostIds(postIds: List<Int>): List<Comment>
}
```

---

## Advanced Optimization Strategies

### 1. Caching Layer

Thêm caching để reduce database hits:

```kotlin
class CachedRepository(
    private val database: AppDatabase,
    private val memoryCache: LruCache<Int, Item>
) {
    suspend fun getItems(ids: List<Int>): List<Item> {
        val cached = mutableListOf<Item>()
        val toFetch = mutableListOf<Int>()
        
        // Check cache first
        ids.forEach { id ->
            memoryCache.get(id)?.let { cached.add(it) }
                ?: toFetch.add(id)
        }
        
        // Batch fetch missing items
        if (toFetch.isNotEmpty()) {
            val fetched = database.itemDao().getItemsByIds(toFetch)
            fetched.forEach { memoryCache.put(it.id, it) }
            cached.addAll(fetched)
        }
        
        return cached
    }
}
```

### 2. DataLoader Pattern

Implement Facebook's DataLoader pattern:

```kotlin
class ItemDataLoader(
    private val itemDao: ItemDao,
    private val scope: CoroutineScope
) {
    private val pending = mutableMapOf<Int, CompletableDeferred<Item?>>()
    private val dispatcher = Executors.newSingleThreadExecutor().asCoroutineDispatcher()
    
    suspend fun load(id: Int): Item? {
        val deferred = CompletableDeferred<Item?>()
        
        withContext(dispatcher) {
            pending[id] = deferred
            
            // Batch after 10ms or 100 items
            delay(10)
            if (pending.size >= 100 || pending.isNotEmpty()) {
                flush()
            }
        }
        
        return deferred.await()
    }
    
    private suspend fun flush() {
        if (pending.isEmpty()) return
        
        val ids = pending.keys.toList()
        val deferreds = pending.toMap()
        pending.clear()
        
        val items = itemDao.getItemsByIds(ids)
        val itemMap = items.associateBy { it.id }
        
        deferreds.forEach { (id, deferred) ->
            deferred.complete(itemMap[id])
        }
    }
}

// Usage
viewModelScope.launch {
    val loader = ItemDataLoader(itemDao, this)
    
    val items = itemIds.map { id ->
        async { loader.load(id) }
    }.awaitAll().filterNotNull()
}
```

### 3. Lazy Loading với Flow

```kotlin
class LazyRepository(private val dao: ItemDao) {
    fun observeItems(ids: List<Int>): Flow<List<Item>> = flow {
        // Emit immediately with cached/available data
        val initial = dao.getItemsByIds(ids)
        emit(initial)
        
        // Then observe for updates
        dao.observeItemsByIds(ids).collect { updates ->
            emit(updates)
        }
    }
}

@Dao
interface ItemDao {
    @Query("SELECT * FROM items WHERE id IN (:ids)")
    fun observeItemsByIds(ids: List<Int>): Flow<List<Item>>
}
```

---

## Testing Your Fixes

### Before Fix - Capture Baseline

```bash
# Capture trace before fix
adb shell perfetto -o /data/misc/perfetto-traces/before.trace -t 10s database

# Run detector
python3 query_loop_detector.py before.trace --json-output before_report.json
```

### After Fix - Verify Improvement

```bash
# Capture trace after fix
adb shell perfetto -o /data/misc/perfetto-traces/after.trace -t 10s database

# Run detector
python3 query_loop_detector.py after.trace --json-output after_report.json

# Compare results
python3 compare_reports.py before_report.json after_report.json
```

### Comparison Script

```python
#!/usr/bin/env python3
import json
import sys

def compare_reports(before_file, after_file):
    with open(before_file) as f:
        before = json.load(f)
    with open(after_file) as f:
        after = json.load(f)
    
    before_patterns = before['summary']['total_patterns']
    after_patterns = after['summary']['total_patterns']
    
    before_impact = before['summary']['total_performance_impact_ms']
    after_impact = after['summary']['total_performance_impact_ms']
    
    print("="*60)
    print("PERFORMANCE COMPARISON")
    print("="*60)
    print(f"\nPatterns Detected:")
    print(f"  Before: {before_patterns}")
    print(f"  After:  {after_patterns}")
    print(f"  Change: {after_patterns - before_patterns} ({(after_patterns/before_patterns-1)*100:+.1f}%)")
    
    print(f"\nPerformance Impact:")
    print(f"  Before: {before_impact:.2f} ms")
    print(f"  After:  {after_impact:.2f} ms")
    print(f"  Saved:  {before_impact - after_impact:.2f} ms")
    print(f"  Improvement: {(1 - after_impact/before_impact)*100:.1f}%")
    
    if after_patterns == 0:
        print("\n✅ All query-in-loop patterns eliminated!")
    elif after_patterns < before_patterns:
        print(f"\n✅ Reduced patterns by {before_patterns - after_patterns}")
    else:
        print(f"\n⚠️  Still has {after_patterns} pattern(s)")

if __name__ == '__main__':
    compare_reports(sys.argv[1], sys.argv[2])
```

---

## Checklist khi Fix Query-in-Loop

- [ ] Identify exact code location từ stack trace
- [ ] Understand why query is in loop
- [ ] Design batch query approach
- [ ] Update DAO với batch query method
- [ ] Refactor calling code
- [ ] Add unit tests cho batch query
- [ ] Capture trace before fix (baseline)
- [ ] Apply fix
- [ ] Capture trace after fix
- [ ] Run detector to verify improvement
- [ ] Measure performance improvement
- [ ] Document the fix in code comments
- [ ] Add regression test

---

## Performance Targets

| Metric | Target | Good | Excellent |
|--------|--------|------|-----------|
| Query count per operation | < 10 | < 5 | 1-2 |
| Total query time | < 100ms | < 50ms | < 20ms |
| Queries in tight loop | 0 | 0 | 0 |
| Batch size | N/A | 50-100 | 100-500 |

---

## Common Mistakes to Avoid

### ❌ Mistake 1: Batch size quá lớn

```kotlin
// Bad: Loading 10,000 items at once
val items = dao.getItemsByIds(tenThousandIds) // OOM!
```

**Fix:** Chunk the IDs

```kotlin
// Good: Process in chunks
val chunkSize = 500
val allItems = itemIds.chunked(chunkSize).flatMap { chunk ->
    dao.getItemsByIds(chunk)
}
```

### ❌ Mistake 2: Không handle missing data

```kotlin
// Bad: Assumes all IDs exist
val itemMap = dao.getItemsByIds(ids).associateBy { it.id }
ids.map { id -> itemMap[id]!! } // Crashes if missing!
```

**Fix:** Handle nulls properly

```kotlin
// Good
val itemMap = dao.getItemsByIds(ids).associateBy { it.id }
ids.mapNotNull { id -> itemMap[id] }
```

### ❌ Mistake 3: Premature optimization

**Don't optimize until you've measured!**

Use the detector tool to identify real bottlenecks, not imagined ones.

---

## Resources

- [Room Database Best Practices](https://developer.android.com/training/data-storage/room)
- [Perfetto Tracing Guide](https://perfetto.dev/docs/)
- [Android Performance Patterns](https://www.youtube.com/playlist?list=PLWz5rJ2EKKc9CBxr3BVjPTPoDPLdPIFCE)
