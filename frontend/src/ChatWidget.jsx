import React, { useState, useRef, useEffect, useCallback } from 'react';
import {
  Sparkles,
  MessageSquare,
  X,
  Send,
  Trash2,
  Minimize2,
  Maximize2,
  AlertCircle,
  Bot,
  User,
} from 'lucide-react';
import { resolveApiUrl, TOKEN_KEY } from './api.js';
import { parseSseBuffer } from './chatStream.js';

const QUICK_PROMPTS = [
  { label: 'GitMetrics Cycle Time', prompt: 'How does GitMetrics calculate PR cycle time?' },
  { label: 'My Repositories', prompt: 'How are my repositories doing and what are my current metrics?' },
  { label: 'Review Bottleneck Status', prompt: 'What are the thresholds for the Review Bottleneck status badge?' },
  { label: 'Activity Heatmap', prompt: 'What does the PR Activity Heatmap show and how do I use it?' },
];

const safeError = (message) => {
  const error = new Error(message);
  error.safeToDisplay = true;
  return error;
};

export default function ChatWidget({ currentPage = 'Overview' }) {
  const [isOpen, setIsOpen] = useState(false);
  const [isMinimized, setIsMinimized] = useState(false);
  const [messages, setMessages] = useState(() => {
    try {
      const saved = sessionStorage.getItem('devpulse_chat_history');
      if (saved) return JSON.parse(saved);
    } catch (_) {}
    return [
      {
        id: 'welcome',
        role: 'assistant',
        text: "Hi! I'm your GitMetrics Assistant. Ask me anything about your team's metrics, platform features, or the codebase architecture.",
      },
    ];
  });
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorNotice, setErrorNotice] = useState(null);

  const messagesEndRef = useRef(null);
  const inputRef = useRef(null);
  const abortControllerRef = useRef(null);

  // Save history to sessionStorage
  useEffect(() => {
    try {
      sessionStorage.setItem('devpulse_chat_history', JSON.stringify(messages));
    } catch (_) {}
  }, [messages]);

  // Auto-scroll to bottom on new message / stream chunk
  const scrollToBottom = useCallback(() => {
    if (messagesEndRef.current) {
      messagesEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, []);

  useEffect(() => {
    if (isOpen && !isMinimized) {
      scrollToBottom();
    }
  }, [messages, isOpen, isMinimized, scrollToBottom]);

  // Focus input when chat opens
  useEffect(() => {
    if (isOpen && !isMinimized && inputRef.current) {
      setTimeout(() => inputRef.current?.focus(), 150);
    }
  }, [isOpen, isMinimized]);

  const handleClearHistory = () => {
    if (isStreaming && abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsStreaming(false);
    }
    const reset = [
      {
        id: 'welcome',
        role: 'assistant',
        text: "Hi! I'm your GitMetrics Assistant. Ask me anything about your team's metrics, platform features, or the codebase architecture.",
      },
    ];
    setMessages(reset);
    sessionStorage.removeItem('devpulse_chat_history');
    setErrorNotice(null);
  };

  const handleSendMessage = async (textToSend) => {
    const query = (textToSend || input).trim();
    if (!query || isStreaming) return;

    setErrorNotice(null);
    setInput('');

    const userMsgId = `user-${Date.now()}`;
    const assistantMsgId = `asst-${Date.now()}`;

    // Add user message & empty assistant placeholder
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: 'user', text: query },
      { id: assistantMsgId, role: 'assistant', text: '', streaming: true },
    ]);

    setIsStreaming(true);

    try {
      const token = localStorage.getItem(TOKEN_KEY);
      if (!token) {
        throw safeError('Please log in to chat with GitMetrics Assistant.');
      }

      abortControllerRef.current = new AbortController();

      // Send recent history for conversational context
      const historyContext = messages
        .filter((m) => m.id !== 'welcome')
        .slice(-6)
        .map((m) => ({ role: m.role, content: m.text }));

      const endpoint = resolveApiUrl('/api/chat');
      const response = await fetch(endpoint, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          message: query,
          current_page: currentPage,
          history: historyContext,
        }),
        signal: abortControllerRef.current.signal,
      });

      if (!response.ok) {
        if (response.status === 401) {
          throw safeError('Session expired. Please log in again.');
        }
        if (response.status === 429) {
          const data = await response.json().catch(() => ({}));
          throw safeError(data.detail || 'Rate limit reached. Please wait a moment before sending another message.');
        }
        if (response.status === 422) {
          const data = await response.json().catch(() => ({}));
          throw safeError(data.detail || 'Message could not be processed.');
        }
        throw safeError(`Server returned HTTP ${response.status}`);
      }

      // Stream SSE chunks
      const reader = response.body.getReader();
      const decoder = new TextDecoder('utf-8');
      let buffer = '';
      let receivedDone = false;
      let assistantText = '';

      const handleEvent = (parsed) => {
        if (typeof parsed.text === 'string') {
          assistantText += parsed.text;
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId
                ? { ...msg, text: msg.text + parsed.text }
                : msg
            )
          );
        }
        if (parsed.error) {
          const message = 'The assistant is temporarily unavailable. Please try again.';
          setErrorNotice(message);
          if (!assistantText.trim()) {
            assistantText = message;
            setMessages((prev) =>
              prev.map((msg) =>
                msg.id === assistantMsgId ? { ...msg, text: message } : msg
              )
            );
          }
        }
        if (parsed.done) {
          receivedDone = true;
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, streaming: false } : msg
            )
          );
        }
      };

      while (true) {
        const { value, done } = await reader.read();
        if (done) {
          buffer += decoder.decode();
          const flushed = parseSseBuffer(buffer, true);
          flushed.events.forEach(handleEvent);
          break;
        }

        buffer += decoder.decode(value, { stream: true });
        const parsedBuffer = parseSseBuffer(buffer);
        buffer = parsedBuffer.remainder;
        parsedBuffer.events.forEach(handleEvent);
      }

      if (!receivedDone) {
        const message = 'The connection closed before the assistant finished. Please try again.';
        setErrorNotice(message);
        if (!assistantText.trim()) {
          setMessages((prev) =>
            prev.map((msg) =>
              msg.id === assistantMsgId ? { ...msg, text: message } : msg
            )
          );
        }
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMsgId ? { ...msg, streaming: false } : msg
          )
        );
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        // User aborted
      } else {
        const errMsg = err.safeToDisplay
          ? err.message
          : 'The assistant connection failed. Please try again.';
        setErrorNotice(errMsg);
        setMessages((prev) =>
          prev.map((msg) =>
            msg.id === assistantMsgId
              ? {
                  ...msg,
                  text: msg.text ? msg.text + `\n\n*(Error: ${errMsg})*` : `⚠️ ${errMsg}`,
                  streaming: false,
                }
              : msg
          )
        );
      }
    } finally {
      setIsStreaming(false);
      abortControllerRef.current = null;
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId ? { ...msg, streaming: false } : msg
        )
      );
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  // Simple Markdown-style formatter for bold, code blocks, lists, headers
  const formatMessageText = (text) => {
    if (!text) return null;

    const lines = text.split('\n');
    return lines.map((line, idx) => {
      // Headers
      if (line.startsWith('### ')) {
        return (
          <h4 key={idx} className="chat-md-h3">
            {line.slice(4)}
          </h4>
        );
      }
      if (line.startsWith('## ')) {
        return (
          <h3 key={idx} className="chat-md-h2">
            {line.slice(3)}
          </h3>
        );
      }
      // Bullet list item
      if (line.startsWith('- ') || line.startsWith('* ')) {
        return (
          <li key={idx} className="chat-md-li">
            {renderInlineMarkdown(line.slice(2))}
          </li>
        );
      }
      // Empty line spacer
      if (!line.trim()) {
        return <div key={idx} className="chat-md-spacer" />;
      }
      return (
        <p key={idx} className="chat-md-p">
          {renderInlineMarkdown(line)}
        </p>
      );
    });
  };

  // Inline formatting: **bold**, `code`
  const renderInlineMarkdown = (str) => {
    const parts = [];
    let remaining = str;
    let keyIdx = 0;

    // Replace bold **text** and inline `code`
    const regex = /(\*\*.*?\*\*|`.*?`)/g;
    const splitArr = remaining.split(regex);

    return splitArr.map((part, i) => {
      if (part.startsWith('**') && part.endsWith('**') && part.length >= 4) {
        return <strong key={i}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
        return (
          <code key={i} className="chat-md-inline-code">
            {part.slice(1, -1)}
          </code>
        );
      }
      return part;
    });
  };

  return (
    <div className="devpulse-chat-widget">
      {/* Floating Trigger Button */}
      {!isOpen && (
        <button
          id="devpulse-chat-trigger"
          className="chat-trigger-btn"
          onClick={() => {
            setIsOpen(true);
            setIsMinimized(false);
          }}
          title="Ask GitMetrics AI Assistant"
          aria-label="Open Ask GitMetrics chat"
        >
          <div className="trigger-pulse-glow" />
          <Sparkles className="trigger-icon" size={20} />
          <span className="trigger-label">Ask GitMetrics</span>
          <span className="trigger-badge">AI</span>
        </button>
      )}

      {/* Chat Window Dialog */}
      {isOpen && (
        <div className={`chat-dialog ${isMinimized ? 'minimized' : ''}`}>
          {/* Header */}
          <div className="chat-header">
            <div className="header-left">
              <div className="assistant-avatar">
                <Sparkles size={16} />
              </div>
              <div className="header-titles">
                <div className="header-title-row">
                  <span className="header-title">Ask GitMetrics</span>
                  <span className="header-badge">Online</span>
                </div>
                <div className="header-context">
                  Context: <span className="context-page">{currentPage}</span>
                </div>
              </div>
            </div>

            <div className="header-actions">
              <button
                className="header-btn"
                onClick={handleClearHistory}
                title="Reset conversation"
                aria-label="Reset conversation"
              >
                <Trash2 size={15} />
              </button>
              <button
                className="header-btn"
                onClick={() => setIsMinimized(!isMinimized)}
                title={isMinimized ? 'Expand chat' : 'Minimize chat'}
                aria-label={isMinimized ? 'Expand' : 'Minimize'}
              >
                {isMinimized ? <Maximize2 size={15} /> : <Minimize2 size={15} />}
              </button>
              <button
                className="header-btn close-btn"
                onClick={() => setIsOpen(false)}
                title="Close chat"
                aria-label="Close chat"
              >
                <X size={16} />
              </button>
            </div>
          </div>

          {!isMinimized && (
            <>
              {/* Messages Body */}
              <div className="chat-messages-container">
                {messages.map((msg) => (
                  <div key={msg.id} className={`chat-message-row ${msg.role}`}>
                    <div className="message-avatar">
                      {msg.role === 'assistant' ? <Bot size={15} /> : <User size={15} />}
                    </div>

                    <div className="message-content-wrapper">
                      <div className="message-bubble">
                        {formatMessageText(msg.text)}

                        {/* Streaming indicator */}
                        {msg.streaming && !msg.text && (
                          <div className="streaming-dots">
                            <span />
                            <span />
                            <span />
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                ))}

                <div ref={messagesEndRef} />
              </div>

              {/* Error Notice */}
              {errorNotice && (
                <div className="chat-error-bar">
                  <AlertCircle size={14} />
                  <span>{errorNotice}</span>
                </div>
              )}

              {/* Quick Prompts Suggestions (shown if few messages) */}
              {messages.length <= 2 && (
                <div className="quick-prompts-tray">
                  <div className="quick-prompts-label">Suggested:</div>
                  <div className="quick-prompts-list">
                    {QUICK_PROMPTS.map((qp, idx) => (
                      <button
                        key={idx}
                        className="quick-prompt-chip"
                        onClick={() => handleSendMessage(qp.prompt)}
                        disabled={isStreaming}
                      >
                        {qp.label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Input Footer */}
              <div className="chat-input-footer">
                <div className="chat-input-box">
                  <textarea
                    ref={inputRef}
                    id="devpulse-chat-input"
                    className="chat-textarea"
                    placeholder="Ask about metrics, formulas, code, or architecture..."
                    rows={1}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={handleKeyDown}
                    disabled={isStreaming}
                  />
                  <button
                    id="devpulse-chat-send"
                    className={`chat-send-btn ${input.trim() ? 'active' : ''}`}
                    onClick={() => handleSendMessage()}
                    disabled={!input.trim() || isStreaming}
                    aria-label="Send message"
                  >
                    <Send size={16} />
                  </button>
                </div>
                <div className="chat-footer-disclaimer">
                  <span>Messages and relevant context may be sent to a third-party AI provider.</span>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
