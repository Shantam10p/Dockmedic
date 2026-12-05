import asyncio
import os
from dotenv import load_dotenv
from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

load_dotenv()

prometheus = {
    "command": "docker",
    "args": ["run", "-i", "--rm", "--network", "dockerrrr_default",
             "-e", "PROMETHEUS_URL=http://prometheus:9090",
             "ghcr.io/pab1it0/prometheus-mcp-server:latest"],
    "transport": "stdio",
}


async def main():
    client = MultiServerMCPClient({"prometheus": prometheus})
    tools = await client.get_tools()


    model = ChatOpenAI(
        model="openai/gpt-4o-mini",
        base_url="https://openrouter.ai/api/v1",
        api_key=os.getenv("OPENROUTER_API_KEY"),
    )
    model = model.bind_tools(tools)

    async def call_model(state: MessagesState):
        reply = await model.ainvoke(state["messages"])
        return {"messages": [reply]}

    graph = StateGraph(MessagesState)
    graph.add_node("model", call_model)
    graph.add_node("tools", ToolNode(tools))
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", tools_condition)
    graph.add_edge("tools", "model")
    agent = graph.compile()

    system_prompt = "You are an on-call dev-ops  engineer. Use Prometheus to check the system and report any problems"
    
    while True: 
        prompt = input("Enter the prompt: ")
        result = await agent.ainvoke({"messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]})

        print(result["messages"][-1].content)


asyncio.run(main())
 