from sqlalchemy import Column, String
from app.core.database import Base

class Package(Base):
    __tablename__ = "package"
    id_package = Column(String, primary_key=True)
    name_package = Column(String, nullable=False)
    detail_package = Column(String)