# Database Best Practices for Expense Tracker

## 📋 Important Notes for Developers

### ✅ Current Implementation (Following Best Practices)

1. **Connection Timeout**: Using `sqlite3.connect('expenses.db', timeout=10)`
2. **Proper Commits**: All write operations use `conn.commit()`
3. **Connection Closing**: All connections are properly closed with `conn.close()`
4. **No Global Connections**: All connections are created within functions
5. **Error Handling**: Try-finally blocks ensure connections are always closed

### 🔧 Database Connection Management

The application follows these patterns:

```python
# ✅ GOOD: Proper connection management
conn = None
try:
    conn = get_db()  # Creates connection with timeout=10
    c = conn.cursor()
    # Database operations
    conn.commit()  # For write operations
    return result
except Exception as e:
    # Error handling
    return fallback
finally:
    if conn:
        conn.close()  # Always close connection
```

### ⚠️ Important: Close DB Browser

**If you have the database open in DB Browser or any other SQLite tool:**

1. **Close the database** in DB Browser before running the Flask app
2. **Don't keep the database open** in multiple tools simultaneously
3. **This prevents "database is locked" errors**

### 🚀 Why This Matters

- **Prevents database locking** issues
- **Ensures data integrity** with proper commits
- **Avoids memory leaks** with proper connection closing
- **Handles concurrent requests** gracefully
- **Provides better error recovery**

### 📝 Development Tips

- Always test database operations with the app running
- Use the timeout parameter to handle brief lock situations
- Check that DB Browser is closed before debugging
- Monitor for any unclosed connections in development

---

*This file documents the database best practices implemented in the Expense Tracker application.*
