      PROGRAM CURVTAB
      IMPLICIT NONE
      REAL CURV, X, XB, X1, X2, XM
      CHARACTER*3 TYPES(15)
      INTEGER I, J
      DATA TYPES /'NON','LIN','QDR','INL','SHO','LON','SIN','REV',
     &  'DHD','DRD','CDD','EXK','VOP','Q10','PWR'/
      DO I = 1, 15
        SELECT CASE (TYPES(I))
        CASE ('INL','SHO','LON')
          XB = 0.0; X1 = 10.0; X2 = 14.0; XM = 0.4
        CASE ('DRD','CDD')
          XB = 8.0; X1 = 14.0; X2 = 0.3; XM = 0.9
        CASE ('EXK')
          XB = 1.0; X1 = -2.0; X2 = 5.0; XM = 10.0
        CASE ('VOP')
          XB = 2.0; X1 = 25.0; X2 = 1.5; XM = 40.0
        CASE ('Q10')
          XB = 20.0; X1 = 0.8; X2 = 2.2; XM = 0.0
        CASE ('PWR')
          XB = 0.5; X1 = 1.5905; X2 = 2.0; XM = 0.0
        CASE DEFAULT
          XB = 5.0; X1 = 15.0; X2 = 25.0; XM = 35.0
        END SELECT
        DO J = -5, 45, 2
          X = REAL(J) + 0.3
          WRITE(*,'(A3,5(1X,F10.4),1X,ES16.8)') TYPES(I), XB, X1, X2,
     &      XM, X, CURV(TYPES(I),XB,X1,X2,XM,X)
        ENDDO
      ENDDO
      END PROGRAM
