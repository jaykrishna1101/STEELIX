import React from 'react'
import { AdminPeoplePage, type AdminPeoplePageProps } from './AdminPeoplePage'

export const AdminDashboardPage: React.FC<AdminPeoplePageProps> = (props) => {
  return <AdminPeoplePage {...props} />
}
