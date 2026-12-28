import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from utils.exception_handlers import register_exception_handlers
from routers import health, ready,auth,ticket,agent_run
from config.db_config import async_engine
from config.milvus_config import create_milvus_client

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 应用启动阶段
    print("ServicePilot 正在启动...")
    try:
        app.state.milvus_client = create_milvus_client()
        print("Milvus 客户端初始化完成")
        yield
    finally:
        # 应用关闭阶段
        try:
            client = getattr(app.state, "milvus_client", None)
            if client is not None:
                await client.close()
                print("Milvus 客户端已关闭")
        finally:
            await async_engine.dispose()
            print("MySQL 连接池已释放")

app = FastAPI(
    title="ServicePilot API",
    lifespan=lifespan,
)

# 注册异常处理函数
register_exception_handlers(app)

# 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*']
)

# 挂载路由
app.include_router(health.router)# 健康检查路由（前后端）
app.include_router(ready.router)# 就绪检查路由(Milvus MySQL检查)
app.include_router(auth.router)# 认证路由（登录）
app.include_router(ticket.router)# 工单路由（创建工单）
app.include_router(agent_run.router)# Agent 任务路由（创建任务、查询任务）


@app.get('/')
def root():
    return {'message': 'Nothing!!!'}

if __name__ == '__main__':
    uvicorn.run(app, host="127.0.0.1", port=8000)