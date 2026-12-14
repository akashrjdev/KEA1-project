document.addEventListener("DOMContentLoaded", function () {
    const chatbot = document.getElementById("kcetChatbot");
    if (!chatbot) return;

    const form = chatbot.querySelector("[data-chat-form]");
    const input = chatbot.querySelector("[data-chat-input]");
    const sendButton = chatbot.querySelector("[data-chat-send]");
    const clearButton = chatbot.querySelector("[data-chat-clear]");
    const messageList = chatbot.querySelector("[data-chat-messages]");
    const status = chatbot.querySelector("[data-chat-status]");
    const welcome = chatbot.querySelector("[data-chat-welcome]");
    const suggestions = Array.from(chatbot.querySelectorAll("[data-chat-suggestion]"));
    const endpoint = chatbot.dataset.endpoint;
    const clearUrl = chatbot.dataset.clearUrl;
    const scope = chatbot.dataset.collegeCode || "general";
    const storageKey = `kcet-chat-${scope}`;
    let history = [];
    let pending = false;

    try {
        const saved = JSON.parse(sessionStorage.getItem(storageKey) || "[]");
        if (Array.isArray(saved)) {
            history = saved.filter(
                (item) =>
                    item &&
                    (item.role === "user" || item.role === "assistant") &&
                    typeof item.content === "string"
            ).slice(-8);
        }
    } catch (error) {
        history = [];
    }

    function persistHistory() {
        try {
            sessionStorage.setItem(storageKey, JSON.stringify(history.slice(-8)));
        } catch (error) {
            // Keep the active conversation usable if browser storage is unavailable.
        }
    }

    function addMessage(role, content, sources) {
        const article = document.createElement("article");
        article.className = `chat-message chat-message-${role}`;
        const paragraph = document.createElement("p");
        paragraph.textContent = content;
        article.appendChild(paragraph);

        if (role === "assistant" && Array.isArray(sources) && sources.length) {
            const sourceSection = document.createElement("div");
            sourceSection.className = "chat-sources";
            const heading = document.createElement("strong");
            heading.textContent = "Sources";
            sourceSection.appendChild(heading);
            const list = document.createElement("ul");
            sources.forEach((source) => {
                if (!source || typeof source.label !== "string") return;
                const item = document.createElement("li");
                if (typeof source.url === "string" && /^https?:\/\//i.test(source.url)) {
                    const link = document.createElement("a");
                    link.href = source.url;
                    link.target = "_blank";
                    link.rel = "noopener noreferrer";
                    link.textContent = source.label;
                    item.appendChild(link);
                } else {
                    item.textContent = source.label;
                }
                list.appendChild(item);
            });
            if (list.childElementCount) {
                sourceSection.appendChild(list);
                article.appendChild(sourceSection);
            }
        }

        messageList.appendChild(article);
        messageList.scrollTop = messageList.scrollHeight;
    }

    function renderHistory() {
        if (history.length) {
            welcome.hidden = true;
            history.forEach((item) => addMessage(item.role, item.content, item.sources));
        }
    }

    function setPending(value) {
        pending = value;
        sendButton.disabled = value;
        clearButton.disabled = value;
        suggestions.forEach((button) => {
            button.disabled = value;
        });
        input.disabled = value;
        status.classList.toggle("chat-status-loading", value);
        if (value) {
            status.classList.remove("chat-status-error");
            status.textContent = "Assistant is thinking...";
        }
    }

    async function sendMessage(rawMessage) {
        const message = (rawMessage || "").trim();
        if (!message || pending) return;

        const previousHistory = history.slice(-8);
        history.push({ role: "user", content: message });
        history = history.slice(-8);
        welcome.hidden = true;
        addMessage("user", message);
        input.value = "";
        persistHistory();
        setPending(true);

        try {
            const response = await fetch(endpoint, {
                method: "POST",
                headers: { "Content-Type": "application/json", Accept: "application/json" },
                body: JSON.stringify({
                    message,
                    history: previousHistory,
                    selected_course: chatbot.dataset.selectedCourse || "",
                    selected_category: chatbot.dataset.selectedCategory || "",
                }),
            });
            const data = await response.json();
            if (!response.ok) {
                throw new Error(data.error || "The assistant could not answer right now.");
            }
            if (typeof data.answer !== "string" || !data.answer.trim()) {
                throw new Error("The assistant returned an empty response.");
            }
            history.push({
                role: "assistant",
                content: data.answer,
                sources: Array.isArray(data.sources) ? data.sources : [],
            });
            history = history.slice(-8);
            persistHistory();
            addMessage("assistant", data.answer, data.sources);
            status.textContent = "";
        } catch (error) {
            status.classList.add("chat-status-error");
            status.textContent = error.message || "Unable to contact the assistant. Please try again.";
        } finally {
            setPending(false);
            input.focus();
        }
    }

    form.addEventListener("submit", (event) => {
        event.preventDefault();
        sendMessage(input.value);
    });

    input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            form.requestSubmit();
        }
    });

    suggestions.forEach((button) => {
        button.addEventListener("click", () => sendMessage(button.dataset.chatSuggestion));
    });

    clearButton.addEventListener("click", async () => {
        history = [];
        try {
            sessionStorage.removeItem(storageKey);
        } catch (error) {
            // The in-memory conversation is still cleared if browser storage is unavailable.
        }
        messageList.replaceChildren(welcome.cloneNode(true));
        messageList.querySelector("[data-chat-welcome]").hidden = false;
        status.classList.remove("chat-status-error");
        status.textContent = "";
        try {
            await fetch(clearUrl, { method: "DELETE", headers: { Accept: "application/json" } });
        } catch (error) {
            // Chat history is browser-only; the local clear is complete even if acknowledgement fails.
        }
        input.focus();
    });

    renderHistory();
});
